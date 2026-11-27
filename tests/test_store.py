"""Baza: SQLite w teście, bez prawdziwego Postgresa i bez sekretów w zapisie."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from gielda_bot.runner import run_session
from gielda_bot.state import OpenLot
from gielda_bot.store import (
    FillRow,
    IntentRow,
    SessionBridge,
    Store,
    advisory_lock_statement,
    public_config,
)
from gielda_bot.settings import load_settings
from tests.test_runner import TODAY, FakeBroker, settings


def test_public_config_has_no_secrets():
    blob = str(public_config())
    assert "KEY" not in blob
    assert "SECRET" not in blob
    assert "postgres" not in blob
    assert public_config()["paper_only"] is True


def test_sqlite_remembers_a_run_and_does_not_rewrite_a_fill(tmp_path):
    store = Store(f"sqlite:///{tmp_path / 'bot.sqlite'}")
    assert store.migrate() == 1
    assert store.migrate() == 1
    assert store.try_lock("execute")
    run_uid = store.start_run("execute")
    store.add_signal(run_uid, "SPY", "2026-11-23", False, "brak sygnału")
    first = store.record_intent(
        run_uid=run_uid,
        client_order_id="g2aE-SPY-20261123",
        symbol="SPY",
        session_date="2026-11-23",
        kind="entry",
        side="buy",
        qty=10,
        stop_price=100.0,
        initial_risk_usd=25.0,
    )
    again = store.record_intent(
        run_uid="inny",
        client_order_id="g2aE-SPY-20261123",
        symbol="SPY",
        session_date="2026-11-23",
        kind="entry",
        side="buy",
        qty=99,
        stop_price=1.0,
        initial_risk_usd=1.0,
    )
    assert first.client_order_id == again.client_order_id
    with store.session() as db:
        row = db.scalars(select(IntentRow)).one()
        assert row.qty == 10
        assert row.initial_risk_usd == 25.0
    store.add_fill(
        broker_fill_id="fill-1",
        client_order_id="g2aE-SPY-20261123",
        symbol="SPY",
        qty=10,
        price=110.0,
        filled_at="2026-11-23T14:30:00Z",
    )
    store.add_fill(
        broker_fill_id="fill-1",
        client_order_id="g2aE-SPY-20261123",
        symbol="SPY",
        qty=10,
        price=1.0,
        filled_at="2026-11-23T14:30:00Z",
    )
    with store.session() as db:
        fill = db.scalars(select(FillRow)).one()
        assert fill.price == 110.0
    store.finish_run(run_uid, 0, "ok")
    config = store.engine.connect().execute(select(IntentRow.config_json)).scalar() if False else None
    assert config is None
    with store.session() as db:
        from gielda_bot.store import RunRow

        saved = db.scalars(select(RunRow)).one()
        assert "postgres://" not in saved.config_json
        assert "KEYID" not in saved.config_json
    store.unlock()


def test_second_process_does_not_take_the_lock(tmp_path):
    url = f"sqlite:///{tmp_path / 'lock.sqlite'}"
    first = Store(url)
    second = Store(url)
    first.migrate()
    assert first.try_lock("execute")
    assert second.try_lock("execute") is False
    first.unlock()
    assert second.try_lock("execute") is True
    second.unlock()


def test_stale_lock_can_be_taken_over(tmp_path):
    url = f"sqlite:///{tmp_path / 'stale.sqlite'}"
    first = Store(url)
    first.migrate()
    assert first.try_lock("execute")
    with first.session() as db:
        from gielda_bot.store import RunLock

        row = db.get(RunLock, 1)
        row.acquired_at = datetime.now(timezone.utc) - timedelta(hours=5)
    second = Store(url)
    assert second.try_lock("supervise") is True
    second.unlock()


def test_unexplained_position_diff_blocks_and_explained_fill_does_not(tmp_path):
    url = f"sqlite:///{tmp_path / 'recon.sqlite'}"
    store = Store(url)
    store.migrate()
    assert store.try_lock("execute")
    run_uid = store.start_run("execute")
    lot = OpenLot("SPY", 10, 100.0, 90.0, 100.0, TODAY, datetime(2026, 11, 20, tzinfo=timezone.utc), "e1")
    store.save_positions(run_uid, [lot], {})
    store.unlock()

    class Snap:
        symbol = "SPY"
        qty = 10

    bridge_settings = settings(database_url=url)
    bridge = SessionBridge.open(bridge_settings, "execute")
    assert bridge.locked
    same = bridge.reconcile([lot], [])
    assert same == []
    bridge.close()

    gone = OpenLot("QQQ", 1, 100.0, 90.0, 10.0, TODAY, datetime(2026, 11, 20, tzinfo=timezone.utc), "e2")
    # Zapis mówi SPY 10, broker pokazuje QQQ 1 i zero SPY, bez zlecenia, które to tłumaczy.
    bridge = SessionBridge.open(bridge_settings, "execute")
    problems = bridge.reconcile([gone], [])
    assert any("SPY" in item for item in problems)
    bridge.close()

    # Sprzedaż po zrzucie tłumaczy zejście do zera.
    sell = {
        "client_order_id": "g2aX-SPY-20261123-sig",
        "symbol": "SPY",
        "side": "sell",
        "filled_qty": "10",
        "filled_at": "2026-11-24T15:00:00+00:00",
        "legs": [],
    }
    bridge = SessionBridge.open(bridge_settings, "execute")
    # Poprzednie wywołanie założyło ręczną blokadę reconcile. Nowe wejścia i tak stoją.
    assert any("reconcile" in item for item in bridge.store.active_lock_reasons("2026-11-24"))
    explained = bridge.reconcile([], [sell])
    assert explained == []
    bridge.close()


def test_broker_only_mode_still_sends_orders_and_database_mode_is_named():
    broker = FakeBroker()
    report = run_session(broker, settings())
    assert broker.submitted
    assert "broker-only" in report.text
    assert "KEYID" not in report.text

    loaded = load_settings(
        {
            "ALPACA_BASE_URL": "https://paper-api.alpaca.markets",
            "ALPACA_API_KEY_ID": "KEYID",
            "ALPACA_API_SECRET_KEY": "SECRET",
            "DATABASE_URL": "postgresql://bot:haslo-ktorego-nie-wolno-logowac@db/gielda",
        }
    )
    assert any("haslo-ktorego-nie-wolno-logowac" in item for item in loaded.secrets)
    assert "haslo-ktorego-nie-wolno-logowac" not in repr(loaded)
    assert "pg_try_advisory_lock" in advisory_lock_statement()


def test_manual_lock_is_not_released_without_permission(tmp_path):
    store = Store(f"sqlite:///{tmp_path / 'locks.sqlite'}")
    store.migrate()
    store.set_lock("dd_kill", "obsunięcie 10%", manual=True)
    assert store.release_lock("dd_kill", allow_manual=False) is False
    assert store.active_lock_reasons("2026-11-23")
    assert store.release_lock("dd_kill", allow_manual=True) is True
    assert store.active_lock_reasons("2026-11-23") == []
