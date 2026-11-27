"""Kopia bazy do pliku JSON i odtworzenie. Nie zapisuje kluczy, bo ich w bazie nie ma.

Dla Postgresa na Renderze asystent może też użyć pg_dump. Ten skrypt działa bez niego,
więc da się go sprawdzić na SQLite.
"""

from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import inspect, text

from gielda_bot.store import Store, make_engine


def dump_database(url: str) -> dict:
    Store(url).migrate()
    engine = make_engine(url)
    payload: dict[str, list] = {}
    with engine.connect() as conn:
        for table in inspect(conn).get_table_names():
            rows = conn.execute(text(f"SELECT * FROM {table}")).mappings().all()
            payload[table] = [dict(row) for row in rows]
    return json.loads(json.dumps(payload, default=str))


def write_backup(url: str, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(dump_database(url), ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def restore_database(url: str, payload: dict) -> None:
    Store(url).migrate()
    engine = make_engine(url)
    with engine.begin() as conn:
        known = set(inspect(conn).get_table_names())
        for table, rows in payload.items():
            if table not in known or not isinstance(rows, list):
                continue
            conn.execute(text(f"DELETE FROM {table}"))
            for row in rows:
                columns = [key for key in row.keys() if key]
                if not columns:
                    continue
                names = ", ".join(columns)
                places = ", ".join(f":{column}" for column in columns)
                conn.execute(text(f"INSERT INTO {table} ({names}) VALUES ({places})"), row)
