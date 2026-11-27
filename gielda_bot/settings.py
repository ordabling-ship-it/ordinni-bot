"""Konfiguracja ze zmiennych środowiskowych. Kluczy nie wolno wypisywać."""

from __future__ import annotations

import os
from dataclasses import dataclass

from gielda_bot.safety import PaperEndpointError, assert_paper_base


class SettingsError(PaperEndpointError):
    """Brak klucza albo zły adres. Dziedziczy po błędzie paper, żeby main zakończył się kodem 2."""


def _flag(value: str | None, default: bool) -> bool:
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in ("1", "true", "yes", "y", "tak")


@dataclass
class Settings:
    base_url: str
    api_key_id: str
    api_secret: str
    dry_run: bool
    kill_switch: bool
    flatten: bool
    data_feed: str
    database_url: str | None = None
    telegram_bot_token: str | None = None
    telegram_chat_id: str | None = None
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    alert_email_from: str | None = None
    alert_email_to: str | None = None
    resend_api_key: str | None = None
    healthchecks_url: str | None = None

    def __repr__(self) -> str:
        return (
            "Settings("
            f"base_url={self.base_url!r}, dry_run={self.dry_run}, "
            f"kill_switch={self.kill_switch}, flatten={self.flatten}, "
            f"data_feed={self.data_feed!r})"
        )

    @property
    def secrets(self) -> list[str]:
        found = [self.api_key_id, self.api_secret]
        if self.database_url:
            found.append(self.database_url)
        for value in (
            self.telegram_bot_token,
            self.smtp_password,
            self.resend_api_key,
            self.healthchecks_url,
        ):
            if value:
                found.append(value)
        return found


def load_settings(env: dict[str, str] | None = None) -> Settings:
    """Czyta środowisko. Domyślnie DRY_RUN=1, czyli bot liczy sygnały i nic nie wysyła.

    ALPACA_BASE_URL musi być dokładnie papierowym adresem. Inny adres = brak startu.
    """
    source = os.environ if env is None else env
    base = assert_paper_base(source.get("ALPACA_BASE_URL", ""))
    key = (source.get("ALPACA_API_KEY_ID") or "").strip()
    secret = (source.get("ALPACA_API_SECRET_KEY") or "").strip()
    if not key or not secret:
        raise SettingsError(
            "Brak ALPACA_API_KEY_ID albo ALPACA_API_SECRET_KEY. "
            "Wpisz je w zmiennych Rendera. Nie wklejaj ich do czatu ani do plików."
        )
    feed = (source.get("ALPACA_DATA_FEED") or "iex").strip().lower()
    if feed not in ("iex", "sip"):
        feed = "iex"
    try:
        smtp_port = int((source.get("SMTP_PORT") or "587").strip() or "587")
    except ValueError:
        smtp_port = 587
    return Settings(
        base_url=base,
        api_key_id=key,
        api_secret=secret,
        dry_run=_flag(source.get("DRY_RUN"), default=True),
        kill_switch=_flag(source.get("KILL_SWITCH"), default=False),
        flatten=_flag(source.get("FLATTEN"), default=False),
        data_feed=feed,
        database_url=(source.get("DATABASE_URL") or "").strip() or None,
        telegram_bot_token=(source.get("TELEGRAM_BOT_TOKEN") or "").strip() or None,
        telegram_chat_id=(source.get("TELEGRAM_CHAT_ID") or "").strip() or None,
        smtp_host=(source.get("SMTP_HOST") or "").strip() or None,
        smtp_port=smtp_port,
        smtp_user=(source.get("SMTP_USER") or "").strip() or None,
        smtp_password=(source.get("SMTP_PASSWORD") or "").strip() or None,
        alert_email_from=(source.get("ALERT_EMAIL_FROM") or "").strip() or None,
        alert_email_to=(source.get("ALERT_EMAIL_TO") or "").strip() or None,
        resend_api_key=(source.get("RESEND_API_KEY") or "").strip() or None,
        healthchecks_url=(source.get("HEALTHCHECKS_PING_URL") or "").strip() or None,
    )
