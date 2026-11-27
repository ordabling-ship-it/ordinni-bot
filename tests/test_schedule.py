"""Kalendarz Nowego Jorku, zerowy obrót i fazy, które nie składają zleceń."""

from datetime import date, datetime, timedelta, timezone

from gielda_bot.market import bars_to_frame
from gielda_bot.runner import run_session
from gielda_bot.schedule import describe_cron_1320, hours_from_calendar, stop_check_window, warsaw_close_utc_note
from gielda_bot.supervise import run_post_close, run_supervise
from tests.test_runner import FakeBroker, settings


def test_cron_1320_is_before_the_open_in_both_seasons():
    summer = datetime(2026, 7, 15, 13, 20, tzinfo=timezone.utc)
    winter = datetime(2026, 11, 23, 13, 20, tzinfo=timezone.utc)
    summer_text = describe_cron_1320(summer)
    winter_text = describe_cron_1320(winter)
    assert "10 minut" in summer_text
    assert "EDT" in summer_text
    assert "70 minut" in winter_text
    assert "EST" in winter_text
    assert "opg" in summer_text


def test_half_day_comes_from_the_alpaca_calendar():
    rows = [{"date": "2026-11-27", "open": "09:30", "close": "13:00"}]
    hours = hours_from_calendar(rows, date(2026, 11, 27))
    assert hours is not None and hours.half_day
    assert hours_from_calendar(rows, date(2026, 11, 26)) is None


def test_stop_check_is_15_to_40_minutes_after_the_open():
    opened = datetime(2026, 11, 23, 14, 30, tzinfo=timezone.utc)
    assert not stop_check_window(opened + timedelta(minutes=10), opened)
    assert stop_check_window(opened + timedelta(minutes=20), opened)
    assert not stop_check_window(opened + timedelta(minutes=50), opened)


def test_warsaw_close_moves_with_dst():
    winter = warsaw_close_utc_note(date(2026, 1, 15))
    summer = warsaw_close_utc_note(date(2026, 7, 15))
    assert "17:30 UTC" in winter
    assert "16:30 UTC" in summer


def test_alpaca_bar_keeps_volume_and_zero_volume_blocks_entries():
    frame = bars_to_frame(
        [
            {"t": "2026-11-20T05:00:00Z", "o": 10, "h": 11, "l": 9, "c": 10, "v": 0},
        ]
    )
    assert float(frame["Volume"].iloc[-1]) == 0
    broker = FakeBroker()
    spy = broker.frames["SPY"].copy()
    spy["Volume"] = 1000.0
    spy.iloc[-1, spy.columns.get_loc("Volume")] = 0
    broker.frames["SPY"] = spy
    report = run_session(broker, settings())
    assert broker.submitted == []
    assert "zerowy obrót" in report.text
    assert report.exit_code == 1


def test_prep_and_report_and_closed_supervise_do_not_send_orders():
    broker = FakeBroker()
    prep = run_session(broker, settings(dry_run=False), phase="prep")
    assert broker.submitted == []
    assert "Faza danych" in prep.text
    assert prep.exit_code == 0

    closed = run_supervise(broker, settings(dry_run=False))
    assert broker.submitted == []
    assert closed.exit_code == 0
    assert "nie wysyłam" in closed.text

    report = run_post_close(broker, settings(dry_run=False))
    assert broker.submitted == []
    assert "niczego nie kupuje" in report.text
    assert "100000.00" in report.text or "100000" in report.text
