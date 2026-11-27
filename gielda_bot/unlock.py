"""Ręczne zdjęcie blokady krytycznej. Nie rusza listy GIELDA_KILL_SWITCH na Alpaca.

Użycie, jeden raz:
    GIELDA_UNLOCK_CRITICAL=1 python -m gielda_bot unlock

Potem ustaw zmienną z powrotem na 0. Inaczej kolejne uruchomienie tej komendy
zdejmie blokadę ponownie. Poranny cron tej komendy nie woła.

Lista GIELDA_KILL_SWITCH zostaje. Żeby bot znów mógł kupować po obsunięciu 10%,
trzeba ją usunąć ręcznie na koncie paper w Alpaca i zostawić KILL_SWITCH=0.
"""

from __future__ import annotations

import os

from gielda_bot.runner import SessionReport
from gielda_bot.store import Store

MANUAL = ("dd_kill", "critical", "reconcile")


def run_unlock(settings) -> SessionReport:
    if os.environ.get("GIELDA_UNLOCK_CRITICAL") != "1":
        return SessionReport(
            text=(
                "Blokady krytycznej nie zdejmuję.\n"
                "Ustaw GIELDA_UNLOCK_CRITICAL=1 i uruchom: python -m gielda_bot unlock\n"
                "Potem ustaw GIELDA_UNLOCK_CRITICAL z powrotem na 0.\n"
                "Ta komenda nie kasuje listy GIELDA_KILL_SWITCH. "
                "Tę listę usuwasz ręcznie na koncie paper w Alpaca."
            ),
            exit_code=2,
        )
    url = getattr(settings, "database_url", None)
    if not url:
        return SessionReport(
            text=(
                "Brak DATABASE_URL, więc w bazie nie ma czego zdejmować.\n"
                "Lista GIELDA_KILL_SWITCH, jeśli jest na koncie paper, zostaje. "
                "Usuń ją ręcznie w Alpaca i zostaw KILL_SWITCH=0."
            ),
            exit_code=2,
        )
    store = Store(url)
    store.migrate()
    released = [name for name in MANUAL if store.release_lock(name, allow_manual=True)]
    if not released:
        text = "W bazie nie było aktywnej blokady krytycznej."
    else:
        text = "Zdjąłem blokady w bazie: " + ", ".join(released) + "."
    text += (
        "\nLista GIELDA_KILL_SWITCH na Alpaca zostaje, dopóki jej nie usuniesz ręcznie.\n"
        "Ustaw GIELDA_UNLOCK_CRITICAL z powrotem na 0."
    )
    return SessionReport(text=text, exit_code=0)