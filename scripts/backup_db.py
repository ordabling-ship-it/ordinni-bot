"""Kopia bazy. Adres bierze ze zmiennej DATABASE_URL. Nie wypisuje go.

    python scripts/backup_db.py var/backup.json
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from gielda_bot.backup import write_backup


def main() -> int:
    url = (os.environ.get("DATABASE_URL") or "").strip()
    if not url:
        print("Brak DATABASE_URL. Nie ma czego kopiować.")
        return 2
    target = Path(sys.argv[1] if len(sys.argv) > 1 else "var/backup.json")
    write_backup(url, target)
    print(f"Zapisano kopię: {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
