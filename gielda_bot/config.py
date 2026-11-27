"""Parametry strategii 2a i limity z backtestu (engine.py) oraz ZASADY.md.

Liczby są celowo takie same jak w teście historycznym. Nie podnoś ryzyka:
backtest uzasadnia 0,25% na transakcję, nie więcej.
"""

from __future__ import annotations

from datetime import timedelta

# ETF-y z uniwersum wariantu „2a MR D1 RSI(2) – ETF”. Tylko długie pozycje.
UNIVERSE: tuple[str, ...] = (
    "SPY",
    "QQQ",
    "IWM",
    "DIA",
    "GLD",
    "TLT",
    "XLK",
    "XLF",
    "XLE",
)

# Nazwa strategii w dzienniku i w client_order_id.
STRATEGY_ID = "2a"
STRATEGY_NAME = "2a MR RSI(2) na ETF"
# Zamrożona wersja reguł. Zmiana parametrów wymaga nowej wersji, nie cichej edycji.
STRATEGY_VERSION = "2a-rsi2-v1"

# Znacznik na koncie paper (lista obserwowanych). Bot go tworzy, nigdy nie kasuje.
KILL_WATCHLIST = "GIELDA_KILL_SWITCH"

# --- sygnał, identycznie jak mr_rsi2 + MR_MGMT w strategies.py ---
RSI_LENGTH = 2
RSI_ENTRY = 10.0          # wejście long, gdy RSI(2) < 10
SMA_TREND = 200           # tylko gdy close > SMA200
SMA_EXIT = 5              # wyjście, gdy close > SMA5
ATR_LENGTH = 14
ATR_STOP_MULT = 2.5       # stop = close - 2,5 * ATR
BE_R = 1.0                # po 1R stop idzie na próg rentowności
MAX_BARS = 10             # time stop: wyjście na otwarciu po 10 pełnych sesjach

# --- limity portfela, identycznie jak class Cfg w engine.py ---
RISK_FRACTION = 0.0025    # 0,25% kapitału na transakcję
MAX_POSITIONS = 8
MAX_OPEN_RISK = 0.03      # suma ryzyka otwartych pozycji
MAX_CORR_POSITIONS = 2    # odrzuć, gdy już 2 otwarte mają korelację > próg
CORR_THRESHOLD = 0.7
CORR_WINDOW = 60
DAILY_LOSS_LIMIT = 0.02   # −2% dnia → brak wejść następnej sesji
WEEKLY_LOSS_LIMIT = 0.05  # −5% tygodnia → brak wejść do końca tygodnia
DD_KILL = 0.10            # −10% od szczytu → wyłączenie na stałe
SLIPPAGE = 0.0003         # 0,03% na stronę, jak koszty bazowe akcji/ETF
MAX_POSITION_NOTIONAL = 0.25
MAX_GROSS = 1.50
# Ostrzejsze limity właściciela. Mogą tylko zmniejszyć pozycję wobec limitów powyżej.
# 1% ryzyka do stopów łącznie z niezrealizowanymi wejściami. Brak dźwigni = 100% brutto.
STRICT_MAX_OPEN_RISK = 0.01
STRICT_MAX_GROSS = 1.00
LOSS_STREAK_TRIGGER = 3   # 3 straty z rzędu
LOSS_STREAK_TRADES = 5    # …obniżają ryzyko o połowę na 5 kolejnych wejść
REDUCED_RISK_FACTOR = 0.5

# Okno uruchomienia: cron 13:20 UTC jest zawsze przed 9:30 ET
# (lato ~10 min, zima ~70 min). 90 minut łapie oba warianty.
PREOPEN_WINDOW = timedelta(minutes=90)
# Kwotowanie starsze niż tyle nie jest „świeże” — nie składamy zleceń.
QUOTE_MAX_AGE = timedelta(minutes=45)

# Adres jedynego dozwolonego API transakcyjnego.
PAPER_BASE_URL = "https://paper-api.alpaca.markets"
DATA_BASE_URL = "https://data.alpaca.markets"
LIVE_TRADING_HOSTS = (
    "api.alpaca.markets",
    "broker-api.alpaca.markets",
)

# Rozjazd gotówka + wartość pozycji vs equity. Powyżej tego: stop wejść.
EQUITY_MISMATCH_TOLERANCE = 0.005  # 0,5%
EQUITY_MISMATCH_ABS = 1.0          # albo więcej niż 1 USD
