"""Strona panelu. Publiczny adres HTTPS, środek za logowaniem."""

from __future__ import annotations

import os
import secrets
from datetime import date, timedelta
from pathlib import Path

from flask import (
    Flask,
    abort,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)
from sqlalchemy import select
from werkzeug.middleware.proxy_fix import ProxyFix

from gielda_bot import config as bot_config
from gielda_bot.scott_reeder.models import CopyExecutionRow, CollectorStateRow, RawPostRow
from gielda_bot.panel import auth
from gielda_bot.panel.accounts import (
    LIVE_PHRASE,
    add_account,
    clear_stop,
    delete_account,
    disable_live,
    emergency_stop,
    enable_live,
    set_active,
)
from gielda_bot.panel.archive import latest_decisions
from gielda_bot.panel.models import AuditEvent, BrokerAccount, SkillFile, SyncRun
from gielda_bot.panel.readout import (
    account_cards,
    bars_for,
    fetch_live,
    last_runs,
    next_cron,
    order_rows,
    pl_number,
    rsi2,
    warsaw,
)
from gielda_bot.store import LockRow, ReportRow, Store

ROOT = Path(__file__).resolve().parents[2]
OPEN = {"/healthz", "/login", "/manifest.webmanifest", "/sw.js", "/robots.txt", "/favicon.ico"}


def create_app(env: dict | None = None, *, database_url: str | None = None, testing: bool = False) -> Flask:
    source = dict(os.environ if env is None else env)
    if database_url is not None:
        source["DATABASE_URL"] = database_url
    app = Flask(
        __name__,
        template_folder=str(Path(__file__).parent / "templates"),
        static_folder=str(Path(__file__).parent / "static"),
        static_url_path="/static",
    )
    secret = (source.get("PANEL_SESSION_SECRET") or "").strip()
    if len(secret) < 32:
        # Nie ma stałego sekretu w kodzie. Bez zmiennej ciasteczko i tak nikogo nie wpuści,
        # bo logowanie wymaga hashu z środowiska.
        secret = secrets.token_urlsafe(32)
    secure = (source.get("PANEL_COOKIE_SECURE") or "1").strip() != "0"
    app.secret_key = secret
    app.config.update(
        ENV_SOURCE=source,
        DATABASE_URL=(source.get("DATABASE_URL") or "").strip(),
        PANEL_DATA_KEY=(source.get("PANEL_DATA_KEY") or "").strip(),
        LOGIN_LIMIT=int(source.get("PANEL_LOGIN_LIMIT") or "5"),
        LOGIN_GLOBAL_LIMIT=int(source.get("PANEL_LOGIN_GLOBAL_LIMIT") or "20"),
        SESSION_COOKIE_NAME="gielda_sesja",
        SESSION_COOKIE_HTTPONLY=True,
        # FIX-15: Strict — ciasteczko panelu nie idzie z żadnym żądaniem z cudzej strony.
        SESSION_COOKIE_SAMESITE="Strict",
        SESSION_COOKIE_SECURE=secure,
        PERMANENT_SESSION_LIFETIME=timedelta(hours=12),
        MAX_CONTENT_LENGTH=256_000,
        TESTING=testing,
        PROPAGATE_EXCEPTIONS=testing,
    )
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)
    app.extensions["store"] = _open_store(app.config["DATABASE_URL"])

    @app.context_processor
    def inject():
        _stopped, _stop_error = _stop_on(app.extensions.get("store"))
        return {
            "csrf": session.get("csrf", ""),
            "logged_in": bool(session.get("user")),
            "who": session.get("user", ""),
            "flash": session.pop("flash", None),
            "stop_on": _stopped,
            "stop_error": _stop_error,
            "pause_on": _pause_on(app.extensions.get("store")),
        }

    @app.before_request
    def guard():
        if request.path.startswith("/static/") or request.path in OPEN:
            return None
        if not session.get("user"):
            return redirect(url_for("login"))
        return None

    @app.after_request
    def headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; style-src 'self'; "
            "script-src 'self' https://cdn.jsdelivr.net; connect-src 'self'; "
            "manifest-src 'self'; worker-src 'self'; "
            "frame-ancestors 'none'; form-action 'self'; base-uri 'none'; object-src 'none'"
        )
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
        if app.config["SESSION_COOKIE_SECURE"]:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        if request.path not in {"/sw.js"} and not request.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/healthz")
    def healthz():
        return "ok", 200

    @app.get("/robots.txt")
    def robots():
        return "User-agent: *\nDisallow: /\n", 200, {"Content-Type": "text/plain; charset=utf-8"}

    @app.get("/manifest.webmanifest")
    def manifest():
        body = {
            "name": "GIELDA panel",
            "short_name": "GIELDA",
            "start_url": "/",
            "scope": "/",
            "display": "standalone",
            "background_color": "#f4f0e6",
            "theme_color": "#1f6b4a",
            "lang": "pl",
            "icons": [
                {"src": "/static/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
                {"src": "/static/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"},
            ],
        }
        return body, 200, {"Content-Type": "application/manifest+json"}

    @app.get("/sw.js")
    def service_worker():
        response = send_from_directory(app.static_folder, "sw.js")
        response.headers["Content-Type"] = "application/javascript; charset=utf-8"
        response.headers["Cache-Control"] = "no-cache"
        return response

    @app.get("/favicon.ico")
    def favicon():
        return redirect(url_for("static", filename="icon-192.png"))

    @app.get("/login")
    def login():
        _ensure_csrf()
        return render_template("login.html", ready=auth.configured(source))

    @app.post("/login")
    def login_post():
        if not _csrf_ok():
            abort(400)
        ip = _ip()
        limit = app.config["LOGIN_LIMIT"]
        store = app.extensions.get("store")
        window = timedelta(minutes=15)
        too_many = render_template("login.html", ready=auth.configured(source), error="Za dużo prób. Odczekaj kwadrans.")
        # Limit na adres: twarda blokada. Zablokowanych prób nie zapisujemy (R5), żeby nie przedłużały blokady.
        if auth.too_many_failures(store, ip, limit=limit, window=window):
            return too_many, 429
        if not auth.configured(source):
            return render_template("login.html", ready=False, error="Panel nie ma hasła w środowisku. Nic nie przyjmie."), 403
        # R5: limit globalny nie blokuje poprawnego hasła — obcy z wielu adresów nie odetną właściciela
        # od panelu (np. od awaryjnego STOP). Przy przekroczeniu złe hasło dostaje 429 bez podpowiedzi.
        global_hot = auth.too_many_global_failures(store, limit=app.config["LOGIN_GLOBAL_LIMIT"], window=window)
        if not auth.check_login(source, request.form.get("username", ""), request.form.get("password", "")):
            auth.record_attempt(store, ip, False)
            if global_hot:
                return too_many, 429
            return render_template("login.html", ready=True, error="Nieprawidłowa nazwa albo hasło."), 401
        auth.record_attempt(store, ip, True)
        session.clear()
        session.permanent = True
        session["user"] = (source.get("PANEL_USER") or "").strip()
        session["csrf"] = auth.new_csrf()
        return redirect(url_for("dashboard"))

    @app.post("/logout")
    def logout():
        if not _csrf_ok():
            abort(400)
        session.clear()
        response = redirect(url_for("login"))
        # FIX-15: po wylogowaniu przeglądarka zapomina pamięć podręczną i dane strony.
        response.headers["Clear-Site-Data"] = '"cache", "storage"'
        return response

    @app.get("/")
    def root():
        return redirect(url_for("dashboard"))

    @app.get("/pulpit")
    def dashboard():
        store = app.extensions.get("store")
        live = _live_snapshot(app)
        cards = account_cards(store, live)
        return render_template(
            "dashboard.html",
            cards=cards,
            money=pl_number,
            paper_read_failed=live is not None and not live.get("ok"),
            chart=_json_chart(cards),
        )

    @app.get("/stan")
    def status():
        store = app.extensions.get("store")
        runs = last_runs(store)
        decisions = latest_decisions(store) if store else []
        verdict = (request.args.get("ocena") or "wszystkie").strip()
        ticker = (request.args.get("ticker") or "").upper().strip()
        shown = []
        for row in decisions:
            grade = row.get("ocena_decyzji") or ""
            if ticker and (row.get("ticker") or "").upper() != ticker:
                continue
            if verdict == "dobra" and not grade.startswith("DOBRA"):
                continue
            if verdict == "zla" and not grade.startswith("ZŁA"):
                continue
            if verdict == "zly_wynik" and (row.get("wynik_dobry") or "") != "NIE":
                continue
            if verdict == "dobry_wynik" and (row.get("wynik_dobry") or "") != "TAK":
                continue
            shown.append(row)
        report = ""
        if store is not None:
            with store.session() as db:
                last = db.scalars(select(ReportRow).order_by(ReportRow.id.desc())).first()
                if last is not None:
                    report = last.markdown or ""
        nxt = next_cron()
        return render_template(
            "status.html",
            runs=runs,
            decisions=shown[:200],
            verdict=verdict,
            ticker=ticker,
            report=report[-12000:],
            next_utc=nxt.strftime("%Y-%m-%d %H:%M UTC"),
            next_waw=warsaw(nxt) + " Warszawa",
            dry=_flag(source.get("DRY_RUN"), default=True),
            kill_env=_flag(source.get("KILL_SWITCH"), default=False),
            flatten=_flag(source.get("FLATTEN"), default=False),
            account=_active_public(store),
            locks=_locks(store),
        )

    @app.get("/scott-reeder")
    def scott_reeder():
        """Zakładka SCOTT REEDER – LIVE STRATEGY."""
        store = app.extensions.get("store")
        posts = []
        executions = []
        state = {}
        if store is not None:
            with store.session() as db:
                rows = db.scalars(
                    select(RawPostRow).order_by(RawPostRow.received_at.desc()).limit(50)
                ).all()
                for r in rows:
                    posts.append(
                        {
                            "post_id": r.post_id,
                            "text": r.text,
                            "published_at": r.published_at.isoformat() if r.published_at else None,
                            "received_at": r.received_at.isoformat() if r.received_at else None,
                            "has_media": r.has_media,
                            "source_url": r.source_url,
                            "fetch_error": r.fetch_error,
                        }
                    )
                exec_rows = db.scalars(
                    select(CopyExecutionRow).order_by(CopyExecutionRow.created_at.desc()).limit(100)
                ).all()
                for r in exec_rows:
                    executions.append(
                        {
                            "ticker": r.ticker,
                            "action": r.action,
                            "status": r.status,
                            "qty": r.qty,
                            "est_price": r.est_price,
                            "stop_price": r.stop_price,
                            "client_order_id": r.client_order_id,
                            "skip_reason": r.skip_reason,
                            "signal_latency_s": r.signal_latency_s,
                            "created_at": r.created_at.isoformat() if r.created_at else None,
                        }
                    )
                st = db.scalars(select(CollectorStateRow)).first()
                if st:
                    state = {
                        "last_poll_at": st.last_poll_at.isoformat() if st.last_poll_at else None,
                        "last_success_at": st.last_success_at.isoformat() if st.last_success_at else None,
                        "last_error": st.last_error,
                        "poll_count": st.poll_count,
                        "error_count": st.error_count,
                        "bearer_configured": st.bearer_configured,
                    }
        return render_template(
            "scott_reeder.html",
            posts=posts,
            executions=executions,
            state=state,
            copy_trading=_flag(source.get("SCOTT_REEDER_COPY"), default=False),
            strategy_learning=_flag(source.get("SCOTT_REEDER_LEARN"), default=False),
            dry=_flag(source.get("DRY_RUN"), default=True),
        )

    @app.get("/zlecenia")
    def orders():
        store = app.extensions.get("store")
        symbol = (request.args.get("symbol") or "").upper().strip()
        side = (request.args.get("side") or "").lower().strip()
        status_name = (request.args.get("status") or "").lower().strip()
        rows = order_rows(store, symbol=symbol, side=side, status=status_name)
        return render_template(
            "orders.html",
            rows=rows,
            symbol=symbol,
            side=side,
            status_name=status_name,
            universe=bot_config.UNIVERSE,
        )

    @app.get("/wykres")
    def chart():
        symbol = (request.args.get("symbol") or "SPY").upper()
        if symbol not in bot_config.UNIVERSE:
            symbol = "SPY"
        store = app.extensions.get("store")
        key, secret, _base, _env = _credentials(app)
        feed = (source.get("ALPACA_DATA_FEED") or "iex").strip().lower()
        bars = bars_for(store, symbol, key, secret, feed=feed)
        closes = [float(bar["c"]) for bar in bars if bar.get("c") is not None]
        rsi = rsi2(closes) if closes else []
        # rsi2 jest liczone od serii close, więc długość równa bars tylko gdy każdy bar ma close.
        if len(rsi) != len(bars):
            rsi = [None] * len(bars)
        markers = _markers(store, symbol)
        payload = {
            "symbol": symbol,
            "labels": [bar["t"] for bar in bars],
            "open": [bar.get("o") for bar in bars],
            "high": [bar.get("h") for bar in bars],
            "low": [bar.get("l") for bar in bars],
            "close": [bar.get("c") for bar in bars],
            "rsi": rsi,
            "sma200": _sma_series(closes, bot_config.SMA_TREND),
            "sma5": _sma_series(closes, bot_config.SMA_EXIT),
            "entries": [item for item in markers if item["kind"] == "wejscie"],
            "exits": [item for item in markers if item["kind"] == "wyjscie"],
        }
        return render_template("chart.html", symbol=symbol, universe=bot_config.UNIVERSE, payload=payload, has_bars=bool(bars))

    @app.get("/strategia")
    def strategy():
        return render_template("strategy.html", rows=_strategy_rows())

    @app.get("/brokerzy")
    def brokers():
        from gielda_bot.panel import brokers_info as info

        return render_template(
            "brokers.html",
            checked=info.CHECKED_ON,
            eu_note=info.EU_ETF_NOTE,
            sections=[
                ("3 brokerów z API na giełdę amerykańską", info.US_BROKERS),
                ("3 brokerów dostępnych w Polsce, najbardziej zgodnych z botem", info.PL_BROKERS),
            ],
            excluded=info.EXCLUDED,
        )

    def research_store():
        from threading import Lock

        from gielda_bot.knowledge_engine import install

        store = app.extensions.get("store")
        if store is None:
            return None
        if not app.extensions.get("tke_ready"):
            with app.extensions.setdefault("tke_init_lock", Lock()):
                if not app.extensions.get("tke_ready"):
                    install(store)
                    app.extensions["tke_ready"] = True
        return store

    @app.route("/baza-wiedzy", methods=["GET", "POST"])
    def research_knowledge():
        from gielda_bot.knowledge_engine import MAX_QUERY, search, status
        from gielda_bot.knowledge_engine_drive import configured

        if request.method == "POST" and not _csrf_ok():
            abort(400)
        query = (request.form.get("q") or "")[:MAX_QUERY]
        pattern = (source.get("KNOWLEDGE_DRIVE_PATTERN") or "").strip()
        state = None
        matches = []
        try:
            store = research_store()
            if store is not None:
                state = status(store)
                matches = search(store, query)
        except Exception:
            state = None
        return render_template(
            "research_knowledge.html", state=state, query=query, matches=matches,
            has_drive=configured(source) and bool(pattern), research_only=True,
        )

    @app.post("/baza-wiedzy/plik")
    def research_upload():
        from werkzeug.exceptions import RequestEntityTooLarge

        from gielda_bot.knowledge_engine import MAX_UPLOAD, KnowledgeError, import_document

        # Nie zmieniaj globalnego limitu bezpieczeństwa dla pozostałych endpointów.
        request.max_content_length = MAX_UPLOAD + 16 * 1024
        request.max_form_parts = 4
        try:
            if not _csrf_ok():
                abort(400)
            uploads = request.files.getlist("document")
        except RequestEntityTooLarge:
            return "Plik przekracza limit 10 MiB lub zawiera nieprawidłowy formularz.", 413
        try:
            store = research_store()
            if store is None:
                raise KnowledgeError("Baza wiedzy niedostępna.")
            if len(uploads) != 1 or not uploads[0].filename or len(request.files) != 1:
                raise KnowledgeError("Wybierz jeden dokument.")
            upload = uploads[0]
            result = import_document(store, upload.filename, upload.stream.read(MAX_UPLOAD + 1))
            message = "Dokument już znajduje się w indeksie." if result["status"] == "duplicate" else "Dokument dodany do indeksu."
            _flash(message, "ok")
        except KnowledgeError as exc:
            _flash(str(exc), "bad")
        except Exception:
            _flash("Nie udało się zapisać dokumentu. Baza wiedzy może być niedostępna.", "bad")
        return redirect(url_for("research_knowledge"), code=303)

    @app.post("/baza-wiedzy/notatka")
    def research_note():
        from gielda_bot.knowledge_engine import KnowledgeError, add_note

        if not _csrf_ok():
            abort(400)
        try:
            store = research_store()
            if store is None:
                raise KnowledgeError("Baza wiedzy niedostępna.")
            document_id = request.form.get("source_id") or ""
            if document_id and (not document_id.isdigit() or len(document_id) > 10):
                raise KnowledgeError("Wybierz źródło z listy albo zostaw puste.")
            add_note(store, request.form.get("title", ""), request.form.get("body", ""),
                     session.get("user", ""), int(document_id) if document_id else None,
                     request.form.get("location", ""))
            _flash("Zapisano niezweryfikowaną notatkę badawczą.", "ok")
        except KnowledgeError as exc:
            _flash(str(exc), "bad")
        except Exception:
            _flash("Nie udało się zapisać notatki.", "bad")
        return redirect(url_for("research_knowledge"), code=303)

    @app.post("/baza-wiedzy/dysk")
    def research_drive_sync():
        from gielda_bot.knowledge_engine import KnowledgeError
        from gielda_bot.knowledge_engine_drive import sync_drive

        if not _csrf_ok():
            abort(400)
        try:
            store = research_store()
            if store is None:
                raise KnowledgeError("Baza wiedzy niedostępna.")
            pattern = (source.get("KNOWLEDGE_DRIVE_PATTERN") or "").strip()
            if not pattern:
                raise KnowledgeError("Ustaw na serwerze dokładny plik lub wzorzec importu Dysku.")
            counts = sync_drive(store, source, pattern=pattern, max_new=1, seconds=18)
            _flash("Dysk: zapisano {imported}, pominięto {skipped}, błędy: {errors}.".format(**counts),
                   "bad" if counts["errors"] else "ok")
        except KnowledgeError as exc:
            _flash(str(exc), "bad")
        except Exception:
            _flash("Nie udało się odczytać Dysku. Możesz wgrać plik ręcznie.", "bad")
        return redirect(url_for("research_knowledge"), code=303)

    @app.get("/hipotezy")
    def research_hypotheses():
        # Widok wyłącznie do odczytu: żaden POST, żadna zmiana stanu, żadne zlecenie.
        from gielda_bot.hypotheses import LEVELS, install as install_hypotheses, list_hypotheses, summary

        levels = []
        items = []
        total = None
        filter_level = (request.args.get("level") or "").strip().upper()
        if filter_level not in LEVELS:
            filter_level = ""
        try:
            store = research_store()
            if store is not None:
                install_hypotheses(store)
                levels = list(LEVELS)
                total = summary(store)
                items = list_hypotheses(store, level=filter_level or None, limit=100)
        except Exception:
            levels = []
        return render_template(
            "research_hypotheses.html", levels=levels, items=items, summary=total,
            filter_level=filter_level, research_only=True,
        )

    @app.get("/umiejetnosci")
    def skills():
        store = app.extensions.get("store")
        files = []
        last = None
        if store is not None:
            with store.session() as db:
                files = db.scalars(select(SkillFile).order_by(SkillFile.folder_label, SkillFile.name)).all()
                last = db.scalars(select(SyncRun).order_by(SyncRun.id.desc())).first()
        from gielda_bot.knowledge.sync import service_account_email

        return render_template(
            "skills.html",
            bundled=_bundled(),
            files=files,
            last=last,
            email=service_account_email(source) or "",
        )

    @app.get("/umiejetnosci/plik/<int:file_id>")
    def skill_file(file_id: int):
        store = app.extensions.get("store")
        if store is None:
            abort(404)
        with store.session() as db:
            row = db.get(SkillFile, file_id)
            if row is None:
                abort(404)
            body = row.body or ""
            name = row.name
            skipped = row.skipped_reason
            folder = row.folder_label
        return render_template("skill_file.html", name=name, body=body, skipped=skipped, folder=folder)

    @app.get("/umiejetnosci/repo")
    def skill_repo():
        relative = request.args.get("plik") or ""
        path = _safe_repo(relative)
        if path is None:
            abort(404)
        return render_template(
            "skill_file.html",
            name=relative,
            body=path.read_text(encoding="utf-8")[:80000],
            skipped="",
            folder="repozytorium na Renderze",
        )

    @app.post("/umiejetnosci/sync")
    def skills_sync():
        if not _csrf_ok():
            abort(400)
        from gielda_bot.knowledge.sync import sync_all

        outcome = sync_all(app.config["DATABASE_URL"], source, budget_seconds=90)
        _flash(outcome.summary, "ok" if outcome.ok else "bad")
        return redirect(url_for("skills"))

    @app.get("/konta")
    def accounts():
        store = app.extensions.get("store")
        rows = []
        audits = []
        if store is not None:
            with store.session() as db:
                rows = db.scalars(select(BrokerAccount).order_by(BrokerAccount.id.asc())).all()
                audits = db.scalars(select(AuditEvent).order_by(AuditEvent.id.desc())).all()[:20]
        return render_template(
            "accounts.html",
            rows=rows,
            audits=audits,
            phrase=LIVE_PHRASE,
            has_key=bool(app.config["PANEL_DATA_KEY"]),
            has_db=store is not None,
        )

    @app.post("/konta")
    def accounts_add():
        if not _csrf_ok():
            abort(400)
        store = app.extensions.get("store")
        if store is None:
            _flash("Najpierw ustaw DATABASE_URL. Bez bazy nie ma gdzie schować klucza.", "bad")
            return redirect(url_for("accounts"))
        result = add_account(
            store,
            name=request.form.get("name", ""),
            environment=request.form.get("environment", ""),
            key_id=request.form.get("key_id", ""),
            secret=request.form.get("secret", ""),
            data_key=app.config["PANEL_DATA_KEY"],
            actor=session.get("user", ""),
            broker=request.form.get("broker", "alpaca"),
        )
        _flash(result.message, "ok" if result.ok else "bad")
        return redirect(url_for("accounts"))

    @app.post("/konta/aktywne")
    def accounts_active():
        if not _csrf_ok():
            abort(400)
        store = _need_store()
        result = set_active(
            store,
            _int_form("account_id"),
            session.get("user", ""),
            password=request.form.get("password", ""),
            password_hash=(source.get("PANEL_PASSWORD_HASH") or "").strip(),
        )
        _flash(result.message, "ok" if result.ok else "bad")
        return redirect(url_for("accounts"))

    @app.post("/konta/live")
    def accounts_live():
        if not _csrf_ok():
            abort(400)
        store = _need_store()
        result = enable_live(
            store,
            account_id=_int_form("account_id"),
            password=request.form.get("password", ""),
            phrase=request.form.get("phrase", ""),
            username=session.get("user", ""),
            password_hash=(source.get("PANEL_PASSWORD_HASH") or "").strip(),
            actor=session.get("user", ""),
        )
        _flash(result.message, "ok" if result.ok else "bad")
        return redirect(url_for("accounts"))

    @app.post("/konta/live-off")
    def accounts_live_off():
        if not _csrf_ok():
            abort(400)
        store = _need_store()
        result = disable_live(store, _int_form("account_id"), session.get("user", ""))
        _flash(result.message, "ok" if result.ok else "bad")
        return redirect(url_for("accounts"))

    @app.post("/konta/usun")
    def accounts_delete():
        if not _csrf_ok():
            abort(400)
        store = _need_store()
        result = delete_account(
            store,
            _int_form("account_id"),
            password=request.form.get("password", ""),
            password_hash=(source.get("PANEL_PASSWORD_HASH") or "").strip(),
            actor=session.get("user", ""),
        )
        _flash(result.message, "ok" if result.ok else "bad")
        return redirect(url_for("accounts"))

    @app.post("/stop")
    def stop():
        if not _csrf_ok():
            abort(400)
        store = _need_store()
        result = emergency_stop(store, session.get("user", ""))
        _flash(result.message, "bad")
        return _back_to_panel()

    @app.post("/stop/zdejmij")
    def stop_clear():
        if not _csrf_ok():
            abort(400)
        store = _need_store()
        result = clear_stop(
            store,
            password=request.form.get("password", ""),
            password_hash=(source.get("PANEL_PASSWORD_HASH") or "").strip(),
            actor=session.get("user", ""),
        )
        _flash(result.message, "ok" if result.ok else "bad")
        return _back_to_panel()

    @app.get("/sterowanie")
    def controls_page():
        from gielda_bot.controls import LEVEL_LABELS, LEVELS, load_controls

        current, note = load_controls(app.extensions.get("store"))
        return render_template(
            "controls.html", current=current, note=note, levels=LEVELS, labels=LEVEL_LABELS
        )

    @app.post("/sterowanie")
    def controls_save():
        from gielda_bot.controls import save_controls

        if not _csrf_ok():
            abort(400)
        store = _need_store()
        try:
            level = int(request.form.get("level", "1"))
        except ValueError:
            level = 0
        result = save_controls(
            store,
            level=level,
            shorts=request.form.get("shorts") == "1",
            leverage=request.form.get("leverage") == "1",
            password=request.form.get("password", ""),
            password_hash=(source.get("PANEL_PASSWORD_HASH") or "").strip(),
            actor=session.get("user", ""),
        )
        _flash(result.message, "ok" if result.ok else "bad")
        return redirect(url_for("controls_page"))

    @app.errorhandler(404)
    def missing(_exc):
        return "Nie ma takiej strony.", 404

    @app.errorhandler(400)
    def bad(_exc):
        return "Żądanie odrzucone. Odśwież stronę i spróbuj jeszcze raz.", 400

    @app.errorhandler(500)
    def crashed(exc):
        app.logger.error("panel %s", exc.__class__.__name__)
        return "Coś poszło nie tak. Zajrzyj do logów Rendera. Zlecenia nie zostały stąd wysłane.", 500

    from gielda_bot.panel.terminal import register as register_terminal

    register_terminal(app, source)
    return app


def bind_address(port: str | None = None) -> str:
    return "0.0.0.0:" + str(port or os.environ.get("PORT") or "10000")


def _open_store(url: str) -> Store | None:
    if not url:
        return None
    try:
        store = Store(url)
        store.migrate()
        return store
    except Exception:
        return None


def _ensure_csrf() -> None:
    if not session.get("csrf"):
        session["csrf"] = auth.new_csrf()


def _csrf_ok() -> bool:
    return auth.csrf_matches(session.get("csrf", ""), request.form.get("csrf", ""))


def _ip() -> str:
    # FIX-09: adres z ProxyFix (ostatni zaufany skok), nie pierwszy wpis X-Forwarded-For,
    # który podaje sam klient — inaczej każdy nowy nagłówek zerowałby limit prób.
    return (request.remote_addr or "")[:64]


def _back_to_panel():
    target = request.referrer or ""
    if not target.startswith(request.host_url):
        target = url_for("dashboard")
    return redirect(target)


def _flash(text: str, kind: str) -> None:
    session["flash"] = {"text": text, "kind": kind}


def _flag(value: str | None, default: bool) -> bool:
    if value is None or str(value).strip() == "":
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "y", "tak"}


def _pause_on(store: Store | None) -> bool:
    if store is None:
        return False
    try:
        with store.session() as db:
            row = db.get(LockRow, "panel_pause")
            return row is not None and row.released_at is None
    except Exception:
        return False


def _stop_on(store: Store | None) -> tuple[bool, str]:
    """FIX-10: zwraca (czy STOP jest włączony, komunikat błędu bazy).

    Błąd odczytu bazy nie jest traktowany jako „STOP wyłączony” — panel pokazuje
    wyraźny komunikat, żeby właściciel nie pomylił awarii z wyłączonym STOP.
    """
    if store is None:
        return False, ""
    try:
        with store.session() as db:
            row = db.get(LockRow, "panel_stop")
            return (row is not None and row.released_at is None), ""
    except Exception:
        return False, "Błąd odczytu bazy panelu — status STOP niepewny."


def _locks(store: Store | None) -> list[str]:
    if store is None:
        return []
    try:
        return store.active_lock_reasons(date.today().isoformat())
    except Exception:
        return []


def _active_public(store: Store | None) -> dict | None:
    if store is None:
        return None
    with store.session() as db:
        row = db.scalars(select(BrokerAccount).where(BrokerAccount.is_active.is_(True))).first()
        if row is None:
            return None
        return {
            "name": row.name,
            "environment": row.environment,
            "live_enabled": row.live_enabled,
            "hint": row.key_hint,
        }


def _credentials(app: Flask, *, paper_only: bool = False) -> tuple[str, str, str, str]:
    """Klucze tylko do odczytu w pamięci tego żądania. Nie wracają do szablonu."""
    store = app.extensions.get("store")
    source = app.config["ENV_SOURCE"]
    nothing = ("", "", "", "")
    if store is not None:
        # FIX-11: gdy w panelu są konta, pokazujemy tylko wskazane. Błąd = brak podglądu,
        # nigdy konto ze zmiennych środowiska udające wybrane.
        try:
            from sqlalchemy import select

            from gielda_bot.panel.models import BrokerAccount

            with store.session() as db:
                has_accounts = (
                    db.scalars(select(BrokerAccount).where(BrokerAccount.broker == "alpaca")).first() is not None
                )
        except Exception:
            return nothing
        if has_accounts:
            if not app.config["PANEL_DATA_KEY"]:
                return nothing
            try:
                from gielda_bot.panel.accounts import load_active_secrets
                from gielda_bot.routing import trading_base_url

                loaded = load_active_secrets(
                    app.config["DATABASE_URL"], app.config["PANEL_DATA_KEY"], paper_only=paper_only
                )
                if loaded is None:
                    return nothing
                base = trading_base_url(environment=loaded.environment, live_enabled=loaded.live_enabled)
            except Exception:
                return nothing
            return loaded.key_id, loaded.secret, base, loaded.environment
    key = (source.get("ALPACA_API_KEY_ID") or "").strip()
    secret = (source.get("ALPACA_API_SECRET_KEY") or "").strip()
    from gielda_bot.config import PAPER_BASE_URL

    return key, secret, PAPER_BASE_URL, "paper"


def _live_snapshot(app: Flask) -> dict | None:
    """Pulpit odczytuje bieżący stan PAPER bez przełączania konta ani składania zleceń."""
    if app.config["DATABASE_URL"] and app.extensions.get("store") is None:
        # Gdy nie znamy aktywnego konta, nie zgadujmy na podstawie zmiennych.
        return None
    key, secret, base, environment = _credentials(app, paper_only=True)
    if not key or not secret or environment != "paper" or base != bot_config.PAPER_BASE_URL:
        return None
    return fetch_live(bot_config.PAPER_BASE_URL, key, secret)


def _need_store() -> Store:
    store = current_store()
    if store is None:
        abort(400)
    return store


def current_store() -> Store | None:
    from flask import current_app

    return current_app.extensions.get("store")


def _int_form(name: str) -> int:
    try:
        return int(request.form.get(name) or "0")
    except ValueError:
        return 0


def _sma_series(closes: list[float], length: int) -> list[float | None]:
    if len(closes) < length:
        return [None] * len(closes)
    import pandas as pd

    from gielda_bot.indicators import sma as sma_fn

    series = sma_fn(pd.Series(closes, dtype="float64"), length)
    out = []
    for value in series.tolist():
        try:
            number = float(value)
        except (TypeError, ValueError):
            out.append(None)
            continue
        out.append(None if number != number else round(number, 4))
    return out


def _json_chart(cards: dict) -> dict:
    return {
        "labels": [point["t"][:16] for point in cards["curve"]],
        "equity": [point["equity"] for point in cards["curve"]],
        "drawdown": [point["dd"] for point in cards["drawdown"]],
    }


def _markers(store: Store | None, symbol: str) -> list[dict]:
    if store is None:
        return []
    from gielda_bot.store import FillRow

    with store.session() as db:
        fills = db.scalars(select(FillRow).where(FillRow.symbol == symbol)).all()
    marks = []
    for row in fills:
        when = (row.filled_at or "")[:10]
        kind = "wejscie" if "E-" in (row.client_order_id or "") or row.client_order_id.startswith("g2aE") else "wyjscie"
        if (row.client_order_id or "").startswith("g2aE"):
            kind = "wejscie"
        elif row.client_order_id:
            kind = "wyjscie"
        marks.append({"t": when, "price": row.price, "kind": kind})
    return marks


def _bundled() -> list[dict]:
    found = []
    for folder, label in (
        (ROOT / ".claude" / "skills", "Plik z repozytorium. Jedzie na Render razem z kodem."),
        (ROOT / "docs" / "ai-skills", "Notatka z repozytorium. Nie steruje zleceniami."),
    ):
        if not folder.exists():
            continue
        for path in sorted(folder.rglob("*.md")):
            found.append({"name": str(path.relative_to(ROOT)), "label": label})
    return found


def _safe_repo(relative: str) -> Path | None:
    rel = Path(relative)
    if rel.is_absolute() or ".." in rel.parts:
        return None
    path = (ROOT / rel).resolve()
    if not str(path).startswith(str(ROOT.resolve())):
        return None
    if path.suffix.lower() != ".md" or not path.is_file():
        return None
    parts = path.parts
    if ".claude" in parts and "skills" in parts:
        return path
    if "docs" in parts and "ai-skills" in parts:
        return path
    return None


def _strategy_rows() -> list[tuple[str, str]]:
    dd = f"{bot_config.MAX_DRAWDOWN * 100:.0f}% od szczytu blokuje nowe wejścia (pozycje zostają pod stopami)"
    return [
        ("Nazwa", bot_config.STRATEGY_NAME),
        ("Wersja", bot_config.STRATEGY_VERSION),
        ("ETF-y", ", ".join(bot_config.UNIVERSE)),
        ("Wejście", f"close > SMA{bot_config.SMA_TREND} i RSI({bot_config.RSI_LENGTH}) < {bot_config.RSI_ENTRY:g}"),
        ("Wyjście", f"close > SMA{bot_config.SMA_EXIT}, albo po {bot_config.MAX_BARS} sesjach, albo stop"),
        ("Stop", f"close − {bot_config.ATR_STOP_MULT:g} × ATR({bot_config.ATR_LENGTH}), obowiązkowy przy każdym kupnie"),
        ("Próg rentowności", f"po {bot_config.BE_R:g}R stop wędruje na próg"),
        ("Ryzyko jednej transakcji", "0,25% kapitału. Po serii strat połowa. Nigdy więcej."),
        ("Pozycje naraz", str(bot_config.MAX_POSITIONS)),
        ("Otwarte ryzyko (ciaśniejszy limit)", "1% kapitału"),
        ("Brutto", "najwyżej 100% kapitału, bez dźwigni"),
        ("Korelacja", f"nie dokłada, gdy już {bot_config.MAX_CORR_POSITIONS} pozycje są skorelowane powyżej {bot_config.CORR_THRESHOLD:g}"),
        ("Strata dnia", "2% — następnego ranka bez nowych wejść"),
        ("Strata tygodnia", "5% — do końca tygodnia bez nowych wejść"),
        ("Obsunięcie od szczytu", dd),
        ("Dokładanie do straty", "zakazane. Drugi raz tego samego ETF-a, dopóki pierwsza sztuka żyje, nie kupuje."),
        ("Świeżość cen", "kwotowanie starsze niż 45 minut albo brak wczorajszej świecy — bez nowych wejść"),
        ("Błąd API albo rozjazd salda", "bez nowych wejść"),
        ("Wyłącznik", "przycisk STOP w panelu, KILL_SWITCH=1 albo lista GIELDA_KILL_SWITCH na Alpaca"),
    ]
