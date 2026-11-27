"""Czas giełdy nowojorskiej. Alpaca podaje znaczniki w UTC."""

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")


def parse_time(value: str | None) -> datetime:
    """ISO-8601 → świadomy czas UTC. Puste pole daje początek epoki, żeby dało się sortować."""
    if not value:
        return datetime.min.replace(tzinfo=timezone.utc)
    text = value.strip().replace("Z", "+00:00")
    if "." in text:
        head, tail = text.split(".", 1)
        digits: list[str] = []
        rest = ""
        for index, char in enumerate(tail):
            if char.isdigit() and rest == "":
                digits.append(char)
            else:
                rest = tail[index:]
                break
        frac = "".join(digits)[:6]
        text = f"{head}.{frac}{rest}" if frac else f"{head}{rest}"
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def et_date(moment: datetime):
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(ET).date()


def session_date(moment: datetime):
    """Dzień sesji NYSE dla świecy dziennej albo punktu historii kapitału.

    Alpaca czasem oznacza dzień północą UTC (wtedy w Nowym Jorku jest jeszcze
    poprzedni wieczór). Północ UTC traktujemy jako etykietę tego dnia, a zwykły
    czas — po przeliczeniu na Nowy Jork.
    """
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    utc = moment.astimezone(timezone.utc)
    if utc.hour == 0 and utc.minute == 0 and utc.second == 0 and utc.microsecond == 0:
        return utc.date()
    return utc.astimezone(ET).date()
