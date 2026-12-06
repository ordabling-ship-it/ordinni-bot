"""Nowe widoki terminala. Odczyt i pauza. Bez składania zleceń."""

from __future__ import annotations

import json
import time

from flask import Response, abort, redirect, render_template, request, session, stream_with_context, url_for

from gielda_bot import config as bot_config
from gielda_bot.activity import query, to_csv
from gielda_bot.decision_trace import load_traces
from gielda_bot.monitor import cron_health
from gielda_bot.panel.livehub import LiveHub
from gielda_bot.panel.readout import account_cards, last_runs, pl_number
from gielda_bot.panel.series import performance
from gielda_bot.store import RunRow
from sqlalchemy import select


def register(app, source) -> None:
    @app.get("/aktywnosc")
    def activity_page():
        store = app.extensions.get("store")
        rows = query(store, limit=200)
        return render_template("activity.html", rows=rows, categories=_categories())

    @app.get("/portfel")
    def portfolio_page():
        store = app.extensions.get("store")
        cards = account_cards(store, None)
        stats = performance(store, "ALL")
        return render_template("portfolio.html", cards=cards, money=pl_number, stats=stats, account=_active(app))

    @app.get("/pozycje")
    def positions_page():
        store = app.extensions.get("store")
        cards = account_cards(store, None)
        return render_template("positions.html", cards=cards, money=pl_number)

    @app.get("/strategie")
    def strategies_page():
        from gielda_bot.selector import SELECTOR_VERSION, SELECTED
        from gielda_bot.techniques import ALL

        rows = []
        for tid in SELECTED:
            tech = ALL.get(tid)
            if tech is None:
                continue
            rows.append({"id": tid, "name": tech.name, "cite": tech.cite, "side": tech.side})
        return render_template(
            "strategies.html",
            version=bot_config.STRATEGY_VERSION,
            selector=SELECTOR_VERSION,
            rows=rows,
            name=bot_config.STRATEGY_NAME,
        )

    @app.get("/decyzje")
    def decisions_page():
        store = app.extensions.get("store")
        symbol = (request.args.get("symbol") or "").upper().strip()
        decision = (request.args.get("decyzja") or "").upper().strip()
        rows = load_traces(store, symbol=symbol, decision=decision, limit=300)
        return render_template("decisions.html", rows=rows, symbol=symbol, decision=decision, universe=bot_config.UNIVERSE)

    @app.get("/wyniki")
    def performance_page():
        return render_template("performance.html", ranges=("1D", "1W", "1M", "3M", "1Y", "ALL"))

    @app.get("/ryzyko")
    def risk_page():
        from gielda_bot.panel.app import _locks

        store = app.extensions.get("store")
        return render_template(
            "risk.html",
            locks=_locks(store),
            pause=_flag_lock(store, "panel_pause"),
            stop=_flag_lock(store, "panel_stop"),
            rows=_risk_rows(),
        )

    @app.get("/zdrowie")
    def health_page():
        store = app.extensions.get("store")
        runs = last_runs(store, limit=8)
        last = _last_start(store)
        from datetime import datetime, timezone

        cron = cron_health(last, datetime.now(timezone.utc))
        hub = _hub(app).snapshot()
        from gielda_bot.heartbeat import latest as latest_heartbeat

        heartbeat = latest_heartbeat(store, datetime.now(timezone.utc))
        return render_template(
            "health.html", runs=runs, cron=cron, hub=hub, account=_active(app), heartbeat=heartbeat
        )

    @app.get("/ustawienia")
    def settings_page():
        from gielda_bot.panel.app import _flag

        return render_template(
            "settings.html",
            dry=_flag(source.get("DRY_RUN"), default=True),
            kill=_flag(source.get("KILL_SWITCH"), default=False),
            flatten=_flag(source.get("FLATTEN"), default=False),
            pause=_flag_lock(app.extensions.get("store"), "panel_pause"),
            account=_active(app),
        )

    @app.post("/pauza")
    def pause_on():
        from gielda_bot.panel.accounts import pause_entries
        from gielda_bot.panel.app import _csrf_ok, _flash, _need_store

        if not _csrf_ok():
            abort(400)
        result = pause_entries(_need_store(), session.get("user", ""))
        _flash(result.message, "bad")
        _remember(app, "pause", result.message)
        return _back()

    @app.post("/pauza/zdejmij")
    def pause_off():
        from gielda_bot.panel.accounts import resume_entries
        from gielda_bot.panel.app import _csrf_ok, _flash, _need_store

        if not _csrf_ok():
            abort(400)
        result = resume_entries(
            _need_store(),
            password=request.form.get("password", ""),
            password_hash=(source.get("PANEL_PASSWORD_HASH") or "").strip(),
            actor=session.get("user", ""),
        )
        _flash(result.message, "ok" if result.ok else "bad")
        _remember(app, "pause", result.message)
        return _back()

    @app.get("/api/rynek")
    def api_market():
        hub = _hub(app)
        if not app.config.get("TESTING"):
            hub.ensure_started()
        payload = hub.snapshot()
        if not payload["current"] and not app.config.get("TESTING"):
            hub.refresh_once()
            payload = hub.snapshot()
            _store_latency(app, payload)
        payload["cron"] = cron_health(_last_start(app.extensions.get("store")), _now())
        payload["alerts"] = _merged_alerts(payload)
        return _json(payload)

    @app.get("/api/strumien")
    def api_stream():
        hub = _hub(app)
        if not app.config.get("TESTING"):
            hub.ensure_started()
        ticks = int(app.config.get("STREAM_TICKS") or 10)
        pause = float(app.config.get("STREAM_PAUSE") or 0.5)

        def generate():
            for _ in range(max(1, ticks)):
                payload = hub.snapshot()
                payload["cron"] = cron_health(_last_start(app.extensions.get("store")), _now())
                yield "data: " + json.dumps(payload, default=str) + "\n\n"
                if pause:
                    time.sleep(pause)

        response = Response(stream_with_context(generate()), mimetype="text/event-stream")
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Accel-Buffering"] = "no"
        return response

    @app.get("/api/zdarzenia")
    def api_events():
        return _json(_events(app))

    @app.get("/api/zdarzenia.csv")
    def api_events_csv():
        rows = _events(app)
        body = "\ufeff" + to_csv(rows)
        return Response(body, mimetype="text/csv; charset=utf-8", headers={"Content-Disposition": "attachment; filename=zdarzenia.csv"})

    @app.get("/api/zdarzenia.json")
    def api_events_json():
        return _json(_events(app))

    @app.get("/api/wykresy")
    def api_charts():
        key = (request.args.get("zakres") or "ALL").upper()
        return _json(performance(app.extensions.get("store"), key))

    @app.get("/api/decyzje")
    def api_decisions():
        symbol = (request.args.get("symbol") or "").upper().strip()
        decision = (request.args.get("decyzja") or "").upper().strip()
        return _json({"rows": load_traces(app.extensions.get("store"), symbol=symbol, decision=decision)})



def _hub(app) -> LiveHub:
    hub = app.extensions.get("livehub")
    if hub is None:
        hub = LiveHub(
            lambda: _paper_keys(app),
            testing=bool(app.config.get("TESTING")),
            store=lambda: app.extensions.get("store"),
        )
        app.extensions["livehub"] = hub
    return hub


def _paper_keys(app) -> tuple[str, str, str, str]:
    from gielda_bot.config import PAPER_BASE_URL
    from gielda_bot.panel.app import _credentials

    key, secret, base, environment = _credentials(app, paper_only=True)
    if environment != "paper" or (base or "").rstrip("/") != PAPER_BASE_URL:
        return "", "", PAPER_BASE_URL, environment or "paper"
    return key, secret, PAPER_BASE_URL, "paper"


def _events(app) -> list[dict]:
    return query(
        app.extensions.get("store"),
        category=(request.args.get("kategoria") or "").strip(),
        severity=(request.args.get("waga") or "").strip(),
        symbol=(request.args.get("symbol") or "").strip(),
        text=(request.args.get("q") or "").strip(),
        limit=1000,
    )


def _json(payload):
    return payload, 200, {"Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store"}


def _active(app):
    from gielda_bot.panel.app import _active_public

    return _active_public(app.extensions.get("store"))


def _flag_lock(store, name: str) -> bool:
    if store is None:
        return False
    from gielda_bot.store import LockRow

    try:
        with store.session() as db:
            row = db.get(LockRow, name)
            return row is not None and row.released_at is None
    except Exception:
        return False


def _last_start(store):
    if store is None:
        return None
    try:
        with store.session() as db:
            row = db.scalars(select(RunRow).order_by(RunRow.id.desc())).first()
    except Exception:
        return None
    if row is None:
        return None
    return row.started_at


def _now():
    from datetime import datetime, timezone

    return datetime.now(timezone.utc)


def _store_latency(app, payload) -> None:
    if payload.get("latency_ms") is None:
        return
    from gielda_bot.panel.series import record_latency

    record_latency(app.extensions.get("store"), "rest", payload["latency_ms"], ok=bool(payload.get("current")))


def _merged_alerts(payload) -> list:
    alerts = list(payload.get("alerts") or [])
    cron = payload.get("cron") or {}
    if cron.get("missed") and not any(item.get("code") == "cron-missed" for item in alerts):
        alerts.append({"severity": "negative", "code": "cron-missed", "text": "Cron 13:20 UTC nie zostawił przebiegu."})
    return alerts


def _categories():
    return ["start", "analysis", "signal", "decision", "order", "fill", "stop", "guard", "api", "reconnect", "error", "session", "pause", "info"]


def _risk_rows():
    return [
        ("Ryzyko jednej transakcji", "0,25% kapitału. Po serii strat połowa. Nigdy więcej."),
        ("Łączne ryzyko do stopów", "1% (ciaśniejszy limit)."),
        ("Strata dnia", "2% — bez nowych wejść."),
        ("Strata tygodnia", "5% — bez nowych wejść do końca tygodnia."),
        ("Obsunięcie", "10% od szczytu blokuje nowe wejścia. Pozycji nie zamyka."),
        ("Stop", "Każde kupno idzie ze stopem u brokera."),
        ("Martyngał i dokładanie", "Zakazane. Wolumen nie rośnie po stracie."),
        ("Świeże kwotowanie", "Bez niego bot nie składa nowego zlecenia na ten symbol."),
        ("Pauza", "Wstrzymuje tylko nowe wejścia. Wyjścia i stopy zostają."),
    ]


def _remember(app, category: str, summary: str) -> None:
    from gielda_bot.activity import record

    record(
        app.extensions.get("store"),
        category=category,
        severity="warning",
        summary=summary,
        source="panel",
        dedupe_seconds=5,
    )


def _back():
    target = request.referrer or ""
    if not target.startswith(request.host_url):
        target = url_for("settings_page")
    return redirect(target)
