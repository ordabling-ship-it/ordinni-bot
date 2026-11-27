"""Kalendarz sesji NYSE. Źródłem prawdy jest zegar i kalendarz Alpaca oraz strefa America/New_York.

Cron Rendera stoi na 13:20 UTC i nie przesuwa się przy zmianie czasu.
Latem (EDT, UTC−4) jest wtedy 9:20, około 10 minut przed otwarciem.
Zimą (EST, UTC−5) jest wtedy 8:20, około 70 minut przed otwarciem.
W obu przypadkach giełda jest jeszcze zamknięta. Bot nie składa zlecenia „opg”:
Alpaca nie pozwala doczepić stopu do zlecenia tylko na otwarcie. Składa zlecenie
rynkowe GTC z klasą OTO. Przy zamkniętym rynku czeka ono na najbliższe otwarcie
i w chwili wykonania uzbraja stop.

Fazy da się wywołać osobno. Poranny cron woła fazę „execute”.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
WARSAW = ZoneInfo("Europe/Warsaw")

# Regularna sesja NYSE. Skrócony dzień ma inne zamknięcie w kalendarzu Alpaca.
REGULAR_OPEN = time(9, 30)
REGULAR_CLOSE = time(16, 0)
# Nadzór stopu: 15–40 minut po otwarciu, żeby fill zdążył dojść, a luka nie została bez stopu.
STOP_CHECK_AFTER = timedelta(minutes=15)
STOP_CHECK_UNTIL = timedelta(minutes=40)


@dataclass(frozen=True)
class SessionHours:
    day: date
    open_local: time
    close_local: time

    @property
    def half_day(self) -> bool:
        return self.close_local < REGULAR_CLOSE


def parse_hhmm(value: str | None, fallback: time) -> time:
    text = (value or "").strip()
    if len(text) == 4 and text.isdigit():
        text = f"{text[:2]}:{text[2:]}"
    parts = text.split(":")
    if len(parts) < 2:
        return fallback
    try:
        return time(int(parts[0]), int(parts[1]))
    except ValueError:
        return fallback


def hours_from_calendar(rows: list[dict], day: date) -> SessionHours | None:
    """Godziny z wiersza kalendarza Alpaca. Brak wiersza = święto albo weekend."""
    for row in rows:
        if str(row.get("date") or "") != day.isoformat():
            continue
        return SessionHours(
            day=day,
            open_local=parse_hhmm(row.get("open") or row.get("session_open"), REGULAR_OPEN),
            close_local=parse_hhmm(row.get("close") or row.get("session_close"), REGULAR_CLOSE),
        )
    return None


def is_session_day(rows: list[dict], day: date) -> bool:
    return hours_from_calendar(rows, day) is not None


def et_clock(moment: datetime) -> datetime:
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=ZoneInfo("UTC"))
    return moment.astimezone(ET)


def describe_cron_1320(moment: datetime) -> str:
    """Jedno zdanie po polsku: ile minut do 9:30 i czy obowiązuje czas letni."""
    local = et_clock(moment)
    offset = local.utcoffset() or timedelta(0)
    hours = int(offset.total_seconds() // 3600)
    if hours == -4:
        season = "czas letni wschodni (EDT, UTC−4): 13:20 UTC to 9:20, około 10 minut przed otwarciem"
    elif hours == -5:
        season = "czas zimowy wschodni (EST, UTC−5): 13:20 UTC to 8:20, około 70 minut przed otwarciem"
    else:
        season = f"przesunięcie UTC{hours:+d}; cron i tak stoi na 13:20 UTC"
    return (
        f"{season}. Zlecenie nie jest typu „tylko otwarcie” (opg). "
        "To rynkowe GTC z dołączonym stopem (OTO), złożone przy zamkniętym rynku, "
        "więc czeka na najbliższe otwarcie."
    )


def minutes_until(moment: datetime, target: datetime) -> int:
    return int((target - moment).total_seconds() // 60)


def stop_check_window(now: datetime, opened_at: datetime) -> bool:
    """Prawda, gdy od otwarcia minęło 15–40 minut. To jest kontrola stopu tego samego dnia."""
    age = now - opened_at
    return STOP_CHECK_AFTER <= age <= STOP_CHECK_UNTIL


def combine_session(day: date, clock: time) -> datetime:
    return datetime(day.year, day.month, day.day, clock.hour, clock.minute, tzinfo=ET)


def warsaw_close_utc_note(day: date) -> str:
    """18:30 czasu Warszawy jako UTC. Zimą UTC+1 → 17:30 UTC, latem UTC+2 → 16:30 UTC."""
    local = datetime(day.year, day.month, day.day, 18, 30, tzinfo=WARSAW)
    utc = local.astimezone(ZoneInfo("UTC"))
    return (
        f"18:30 Europe/Warsaw w dniu {day.isoformat()} to {utc.strftime('%H:%M')} UTC "
        f"(zima UTC+1 = 17:30 UTC, lato UTC+2 = 16:30 UTC)."
    )
