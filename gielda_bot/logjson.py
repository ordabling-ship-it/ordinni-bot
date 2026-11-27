"""Jedna linia JSON na zdarzenie. Czas w UTC. Sekrety wycięte."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from gielda_bot.config import STRATEGY_VERSION
from gielda_bot.safety import redact


def emit_log(settings, stream, **fields) -> None:
    payload = {
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "strategy_version": STRATEGY_VERSION,
    }
    for key, value in fields.items():
        if isinstance(value, str):
            payload[key] = redact(value, settings.secrets)
        else:
            payload[key] = value
    stream.write(json.dumps(payload, ensure_ascii=False) + "\n")
