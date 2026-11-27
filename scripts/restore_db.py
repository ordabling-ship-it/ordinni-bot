"""Odtworzenie bazy z pliku JSON. Nadpisuje tabele. Nie wypisuje adresu.

    DATABASE_URL=... python scripts/restore_db.py var/backup.json
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from gielda_bot.backup import restore_database


def main() -> int:
    url = (os.environ.get("DATABASE_URL") or "").strip()
    if not url or len(sys.argv) < 2:
        print("Podaj DATABASE_URL i ścieżkę pliku kopii.")
        return 2
    payload = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    restore_database(url, payload)
    print("Odtworzono bazę z kopii.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
