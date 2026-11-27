"""Świece dzienne i kwotowania. Bot nie używa ceny, która nie pasuje do ostatniej sesji."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone

import pandas as pd

from gielda_bot.timeutil import ET, et_date, parse_time, session_date


@dataclass(frozen=True)
class Quote:
    bid: float
    ask: float
    time: datetime

    @property
    def mid(self) -> float:
        if self.bid <= 0 or self.ask <= 0:
            return float("nan")
        return (self.bid + self.ask) / 2.0

    def fresh(self, now: datetime, max_age: timedelta) -> bool:
        if self.bid <= 0 or self.ask <= 0 or self.ask < self.bid:
            return False
        if self.mid != self.mid:
            return False
        moment = self.time if self.time.tzinfo else self.time.replace(tzinfo=timezone.utc)
        age = now - moment
        return timedelta(minutes=-2) <= age <= max_age

    def usable_before_open(self, now: datetime, previous_session: date) -> bool:
        """Kwotowanie nadaje się do wyceny przed otwarciem.

        Darmowy strumień IEX przed 9:30 często nie ma świeżego bid/ask z ostatnich
        45 minut. O 8:20 zimą ostatni druk bywa z wczorajszego zamknięcia, a w
        poniedziałek z piątku. Sygnał i tak jest ze wczorajszej świecy dziennej,
        a zlecenie jest rynkowe na otwarcie ze stopem u brokera. Dlatego przed
        otwarciem wystarczy, że kwotowanie jest z poprzedniej sesji regularnej
        (od 9:30 czasu Nowego Jorku) albo późniejsze (po sesji, noc, pre-market).
        Starsze niż ta sesja — na przykład sprzed dwóch dni — odpada.
        """
        if self.bid <= 0 or self.ask <= 0 or self.ask < self.bid or self.mid != self.mid:
            return False
        moment = self.time if self.time.tzinfo else self.time.replace(tzinfo=timezone.utc)
        moment = moment.astimezone(timezone.utc)
        current = now if now.tzinfo else now.replace(tzinfo=timezone.utc)
        current = current.astimezone(timezone.utc)
        if moment > current + timedelta(minutes=2):
            return False
        previous_open = datetime.combine(previous_session, time(9, 30), tzinfo=ET)
        return moment >= previous_open.astimezone(timezone.utc)


def frame_dates(frame: pd.DataFrame) -> list[date]:
    dates: list[date] = []
    for stamp in frame.index:
        if isinstance(stamp, datetime):
            dates.append(stamp.date() if stamp.tzinfo is None else et_date(stamp))
        elif isinstance(stamp, date):
            dates.append(stamp)
        else:
            dates.append(pd.Timestamp(stamp).date())
    return dates


def completed_bars(frame: pd.DataFrame, today: date) -> pd.DataFrame:
    """Zostawia tylko świece zamknięte przed dzisiejszą sesją (bez niedokończonego dnia)."""
    keep = [day < today for day in frame_dates(frame)]
    return frame.loc[keep].copy()


def bars_to_frame(rows: list[dict]) -> pd.DataFrame:
    """Odpowiedź Alpaca (t, o, h, l, c) → ramka Open/High/Low/Close jak w backteście."""
    records = []
    index = []
    for row in rows:
        try:
            moment = parse_time(row["t"])
            high = float(row["h"])
            low = float(row["l"])
            close = float(row["c"])
            opened = float(row["o"])
        except (KeyError, TypeError, ValueError):
            continue
        if close <= 0 or high < low:
            continue
        raw_volume = row.get("v", row.get("volume"))
        try:
            volume = float(raw_volume) if raw_volume is not None and raw_volume != "" else float("nan")
        except (TypeError, ValueError):
            volume = float("nan")
        records.append(
            {"Open": opened, "High": high, "Low": low, "Close": close, "Volume": volume}
        )
        index.append(pd.Timestamp(session_date(moment)))
    frame = pd.DataFrame(records, index=pd.DatetimeIndex(index))
    if frame.empty:
        return frame
    frame = frame[~frame.index.duplicated(keep="last")].sort_index()
    return frame


def history_points(payload: dict) -> list[tuple[date, float]]:
    """Dzienna historia kapitału z /v2/account/portfolio/history. Pomija puste punkty."""
    stamps = payload.get("timestamp") or []
    equities = payload.get("equity") or []
    by_day: dict[date, float] = {}
    for stamp, equity in zip(stamps, equities):
        if equity is None:
            continue
        try:
            moment = datetime.fromtimestamp(int(stamp), tz=timezone.utc)
            value = float(equity)
        except (TypeError, ValueError, OSError):
            continue
        if value != value or value <= 0:
            continue
        by_day[session_date(moment)] = value
    return sorted(by_day.items())


def quote_from_alpaca(payload: dict) -> Quote | None:
    """Ostatnie kwotowanie IEX/SIP: bp = bid, ap = ask, t = czas."""
    try:
        return Quote(bid=float(payload["bp"]), ask=float(payload["ap"]), time=parse_time(payload["t"]))
    except (KeyError, TypeError, ValueError):
        return None
