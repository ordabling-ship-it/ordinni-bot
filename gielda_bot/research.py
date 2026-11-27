"""Notatki analityczne. Nie importuje brokera i nie składa zleceń.

Jak źródła nie ma, zostawia napis BRAK DANYCH. Wyjątek z tej funkcji
nie może dojść do ścieżki stopów: komenda research łapie błąd sama.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from gielda_bot.schedule import WARSAW

ROOT = Path(__file__).resolve().parents[1] / "docs" / "ai-skills"


def build_note(kind: str) -> str:
    allowed = {
        "morning": "morning-note.md",
        "catalysts": "catalyst-calendar.md",
        "thesis": "thesis-tracker.md",
        "earnings": "earnings-preview.md",
        "ideas": "idea-generation.md",
    }
    name = allowed.get(kind)
    if name is None:
        raise ValueError("Nieznana notatka. Dozwolone: morning, catalysts, thesis, earnings, ideas.")
    path = ROOT / name
    template = path.read_text(encoding="utf-8") if path.exists() else "BRAK DANYCH"
    now = datetime.now(timezone.utc)
    warsaw = now.astimezone(WARSAW)
    return (
        f"NOTATKA ANALITYCZNA — {kind}\n"
        f"UTC: {now.strftime('%Y-%m-%d %H:%M')} | Warszawa: {warsaw.strftime('%Y-%m-%d %H:%M')}\n"
        "Ta notatka nie składa zleceń i nie zmienia parametrów.\n"
        "Kursy spoza tego, co bot sam odczytał: BRAK DANYCH.\n\n"
        + template
    )
