"""Alerty, puls i kopia bazy. Bez prawdziwej sieci i bez sekretów w tekście."""

import io
import json
from datetime import datetime, timedelta, timezone

from gielda_bot.alerts import AlertRouter, format_alert, ping_healthchecks
from gielda_bot.backup import dump_database, restore_database, write_backup
from gielda_bot.logjson import emit_log
from gielda_bot.settings import Settings
from gielda_bot.store import Store

PAPER = "https://paper-api.alpaca.markets"


def _settings(**extra) -> Settings:
    values = dict(
        base_url=PAPER,
        api_key_id="KEYID",
        api_secret="SECRET",
        dry_run=True,
        kill_switch=False,
        flatten=False,
        data_feed="iex",
    )
    values.update(extra)
    return Settings(**values)


class Http:
    def __init__(self):
        self.calls = []

    def post(self, url, **kwargs):
        self.calls.append(("POST", url, kwargs))

        class Response:
            status_code = 200

        return Response()

    def get(self, url, **kwargs):
        self.calls.append(("GET", url))

        class Response:
            status_code = 200

        return Response()


class Smtp:
    sent = []

    def __init__(self, host, port):
        self.host = host
        self.port = port

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def login(self, user, password):
        return None

    def send_message(self, message):
        Smtp.sent.append(message.get_content())


def test_telegram_and_email_say_when_and_whether_trading_is_blocked():
    http = Http()
    settings = _settings(
        telegram_bot_token="123:ABC",
        telegram_chat_id="99",
        smtp_host="smtp.example",
        smtp_user="bot",
        smtp_password="haslo-poczty",
        alert_email_from="bot@example.com",
        alert_email_to="wlasciciel@example.com",
    )
    Smtp.sent = []
    router = AlertRouter(settings, http=http, smtp_factory=Smtp)
    text = format_alert(what="Pozycja SPY bez stopu", blocked=True, exposure="1000 USD brutto, czyli 1.0% kapitału")
    channels = router.send(text, "naked-stop")
    assert channels == ["telegram", "email"]
    body = http.calls[0][2]["json"]["text"]
    assert "UTC" in body and "Warszawa" in body
    assert "zablokowane: tak" in body
    assert "1.0%" in body
    assert "123:ABC" not in body
    assert "haslo-poczty" not in Smtp.sent[0]
    assert router.send(text, "naked-stop") == ["telegram", "email"]


def test_identical_alert_is_throttled(tmp_path):
    store = Store(f"sqlite:///{tmp_path / 'alert.sqlite'}")
    store.migrate()
    now = datetime.now(timezone.utc)
    store.remember_alert("limit", now)
    assert store.recent_alert("limit", now - timedelta(minutes=5))
    http = Http()
    settings = _settings(telegram_bot_token="123:ABC", telegram_chat_id="99")
    router = AlertRouter(settings, store=store, http=http)
    assert router.send("cokolwiek", "limit") == []
    assert http.calls == []


def test_healthcheck_ping_stays_on_the_dead_man_host_and_hides_the_url():
    http = Http()
    assert ping_healthchecks("https://hc-ping.com/uuid-ktorego-nie-logujemy", "start", http)
    assert http.calls[0][1].endswith("/start")
    assert ping_healthchecks("https://evil.example/uuid", "fail", http) is False
    assert ping_healthchecks(None, "success", http) is False


def test_json_log_redacts_secrets():
    stream = io.StringIO()
    emit_log(
        _settings(),
        stream,
        run_id="abc",
        phase="execute",
        event="finished",
        symbol="SPY",
        order_id="g2aE-SPY-20261123",
        detail="w logu jest KEYID",
    )
    line = stream.getvalue()
    payload = json.loads(line)
    assert payload["symbol"] == "SPY"
    assert payload["strategy_version"]
    assert "KEYID" not in line
    assert payload["ts"].endswith("Z")


def test_backup_round_trip_restores_a_signal(tmp_path):
    url = f"sqlite:///{tmp_path / 'src.sqlite'}"
    store = Store(url)
    store.migrate()
    store.add_signal("run-1", "SPY", "2026-11-23", False, "test")
    path = write_backup(url, tmp_path / "backup.json")
    assert "KEYID" not in path.read_text(encoding="utf-8")
    empty = {table: [] for table in dump_database(url)}
    restore_database(url, empty)
    from sqlalchemy import select

    from gielda_bot.store import SignalRow

    with store.session() as db:
        assert db.scalars(select(SignalRow)).all() == []
    restore_database(url, json.loads(path.read_text(encoding="utf-8")))
    with store.session() as db:
        row = db.scalars(select(SignalRow)).one()
        assert row.symbol == "SPY"
        assert row.skip_reason == "test"
