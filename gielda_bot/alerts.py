"""Alerty: Telegram i e-mail. Ten sam komunikat nie idzie drugi raz przez 30 minut.

Bez tokenów funkcja nic nie wysyła i nie rzuca błędu. Awaria kanału nie zatrzymuje stopów.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from urllib.parse import urlparse

from gielda_bot.safety import redact
from gielda_bot.schedule import WARSAW

THROTTLE = timedelta(minutes=30)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def format_alert(*, what: str, blocked: bool, exposure: str, when: datetime | None = None) -> str:
    moment = when or _now()
    warsaw = moment.astimezone(WARSAW)
    return (
        f"GIELDA: {what}\n"
        f"Czas UTC: {moment.strftime('%Y-%m-%d %H:%M:%S')}\n"
        f"Czas Warszawa: {warsaw.strftime('%Y-%m-%d %H:%M:%S')}\n"
        f"Nowe wejścia zablokowane: {'tak' if blocked else 'nie'}\n"
        f"Ekspozycja: {exposure}"
    )


class AlertRouter:
    def __init__(self, settings, store=None, http=None, smtp_factory=None):
        self.settings = settings
        self.store = store
        self.http = http
        self.smtp_factory = smtp_factory
        self.sent: list[str] = []

    def send(self, text: str, fingerprint: str) -> list[str]:
        cleaned = redact(text, self.settings.secrets)
        if self._recent(fingerprint):
            return []
        channels: list[str] = []
        if self.settings.telegram_bot_token and self.settings.telegram_chat_id:
            if self._telegram(cleaned):
                channels.append("telegram")
        if self.settings.resend_api_key and self.settings.alert_email_to:
            if self._resend(cleaned):
                channels.append("email")
        elif self.settings.smtp_host and self.settings.alert_email_to and self.settings.alert_email_from:
            if self._smtp(cleaned):
                channels.append("email")
        if channels:
            self._remember(fingerprint)
            self.sent.extend(channels)
        return channels

    def _recent(self, fingerprint: str) -> bool:
        if self.store is None or not hasattr(self.store, "recent_alert"):
            return False
        return bool(self.store.recent_alert(fingerprint, _now() - THROTTLE))

    def _remember(self, fingerprint: str) -> None:
        if self.store is not None and hasattr(self.store, "remember_alert"):
            self.store.remember_alert(fingerprint, _now())

    def _telegram(self, text: str) -> bool:
        if self.http is None:
            return False
        url = f"https://api.telegram.org/bot{self.settings.telegram_bot_token}/sendMessage"
        try:
            response = self.http.post(
                url,
                json={"chat_id": self.settings.telegram_chat_id, "text": text},
                timeout=10,
            )
        except Exception:
            return False
        return getattr(response, "status_code", 0) < 400

    def _resend(self, text: str) -> bool:
        if self.http is None:
            return False
        try:
            response = self.http.post(
                "https://api.resend.com/emails",
                headers={"Authorization": f"Bearer {self.settings.resend_api_key}"},
                json={
                    "from": self.settings.alert_email_from or "gielda@example.com",
                    "to": [self.settings.alert_email_to],
                    "subject": "GIELDA — alert",
                    "text": text,
                },
                timeout=10,
            )
        except Exception:
            return False
        return getattr(response, "status_code", 0) < 400

    def _smtp(self, text: str) -> bool:
        if self.smtp_factory is None:
            return False
        message = EmailMessage()
        message["From"] = self.settings.alert_email_from
        message["To"] = self.settings.alert_email_to
        message["Subject"] = "GIELDA — alert"
        message.set_content(text)
        try:
            with self.smtp_factory(self.settings.smtp_host, self.settings.smtp_port) as client:
                if self.settings.smtp_user:
                    client.login(self.settings.smtp_user, self.settings.smtp_password or "")
                client.send_message(message)
        except Exception:
            return False
        return True


def ping_healthchecks(url: str | None, kind: str, http=None) -> bool:
    """Dead-man switch poza Renderem. Adresu nie wolno wypisać (jest jak hasło)."""
    if not url or http is None:
        return False
    base = url.rstrip("/")
    suffix = {"start": "/start", "fail": "/fail", "success": ""}.get(kind, "")
    target = base + suffix
    host = urlparse(target).hostname or ""
    if host not in ("hc-ping.com", "healthchecks.io"):
        return False
    try:
        response = http.get(target, timeout=10)
    except Exception:
        return False
    return getattr(response, "status_code", 0) < 400


def critical_fingerprints(reasons: list[str]) -> list[tuple[str, str]]:
    """Krótka lista zdarzeń, które mają obudzić właściciela."""
    found = []
    for reason in reasons:
        text = reason.lower()
        if "stop" in text and ("brak" in text or "nie pokry" in text or "bez stopu" in text):
            found.append(("naked-stop", reason))
        elif "rozjazd" in text:
            found.append(("reconcile", reason))
        elif "nieznany" in text:
            found.append(("unknown-order", reason))
        elif "nieśwież" in text or "zerowy obrót" in text or "niepełne" in text:
            found.append(("stale-data", reason))
        elif "obsunięcie" in text or "strata" in text:
            found.append(("limit", reason))
    return found


def exposure_text(equity: float, gross: float) -> str:
    if equity <= 0:
        return "brak odczytu kapitału"
    return f"{gross:.0f} USD brutto, czyli {gross / equity * 100:.1f}% kapitału"
