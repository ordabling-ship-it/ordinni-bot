"""Uruchomienie: python -m gielda_bot [execute|prep|supervise|report]

Bez argumentu zostaje poranny cron: faza execute.
"""

import sys

from gielda_bot.main import main

if __name__ == "__main__":
    phase = sys.argv[1] if len(sys.argv) > 1 else "execute"
    topic = sys.argv[2] if len(sys.argv) > 2 else None
    raise SystemExit(main(phase=phase, topic=topic))
