"""Punkt wejścia crona. Kończy się kodem 0, gdy sesja jest obsłużona, i innym, gdy trzeba zajrzeć do logu."""

from __future__ import annotations

import sys
import uuid

from gielda_bot.alerts import critical_fingerprints, format_alert, ping_healthchecks
from gielda_bot.broker import AlpacaPaperClient
from gielda_bot.logjson import emit_log
from gielda_bot.runner import run_session
from gielda_bot.safety import ConfigError, redact
from gielda_bot.settings import SettingsError, load_settings


def main(environ: dict | None = None, broker_factory=None, phase: str | None = None, topic: str | None = None) -> int:
    chosen = (phase or "execute").strip().lower()
    if chosen == "gpw":
        from gielda_bot.gpw_sim import run_cli

        return run_cli()
    if chosen == "research":
        try:
            from gielda_bot.research import build_note

            print(build_note(topic or "morning"))
            print("Koniec notatki. Zlecenia, stopy i limity nie były ruszane.")
            return 0
        except Exception as exc:
            print(f"Notatka się nie udała ({exc.__class__.__name__}). Handel nie był ruszany.")
            return 1
    try:
        settings = load_settings(environ)
    except (SettingsError, ConfigError) as exc:
        # W tym komunikacie nie ma kluczy — jeszcze ich nie przyjęliśmy albo adres jest zły.
        print(str(exc))
        return 2
    http = _http_if_configured(settings)
    run_id = uuid.uuid4().hex
    ping_healthchecks(settings.healthchecks_url, "start", http)
    broker = broker_factory(settings) if broker_factory else AlpacaPaperClient(settings)
    try:
        if chosen == "supervise":
            from gielda_bot.supervise import run_supervise

            report = run_supervise(broker, settings)
        elif chosen == "report":
            from gielda_bot.supervise import run_post_close

            report = run_post_close(broker, settings)
        elif chosen == "unlock":
            from gielda_bot.unlock import run_unlock

            report = run_unlock(settings)
        else:
            report = run_session(
                broker,
                settings,
                phase="prep" if chosen == "prep" else "execute",
                run_id=run_id,
            )
    except Exception as exc:  # ostatnia siatka: cron ma zostawić czytelny ślad, nie stos
        print(redact(f"Nieoczekiwany błąd: {exc}", settings.secrets))
        ping_healthchecks(settings.healthchecks_url, "fail", http)
        emit_log(settings, sys.stdout, run_id=run_id, phase=chosen, event="crash", symbol="", order_id="")
        return 1
    print(report.text)
    ping_healthchecks(settings.healthchecks_url, "fail" if report.exit_code else "success", http)
    _notify(settings, report, http)
    emit_log(
        settings,
        sys.stdout,
        run_id=getattr(report, "run_id", None) or run_id,
        phase=chosen,
        event="finished",
        symbol="",
        order_id="",
        exit_code=report.exit_code,
    )
    return report.exit_code


def _http_if_configured(settings):
    if not (settings.healthchecks_url or settings.telegram_bot_token or settings.resend_api_key):
        return None
    import requests

    return requests


def _notify(settings, report, http) -> None:
    if http is None or not (settings.telegram_bot_token or settings.resend_api_key or settings.smtp_host):
        return
    from gielda_bot.alerts import AlertRouter

    found = critical_fingerprints(report.blocked_reasons or [])
    if report.exit_code and not found:
        found = [("run-failed", "Uruchomienie zakończyło się błędem.")]
    if not found:
        return
    router = AlertRouter(settings, http=http)
    for fingerprint, reason in found:
        text = format_alert(what=reason, blocked=True, exposure="sprawdź raport sesji")
        router.send(text, fingerprint)
