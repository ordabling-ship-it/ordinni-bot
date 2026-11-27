"""Trwały stan w PostgreSQL. Testy używają SQLite. Bez DATABASE_URL bot zostaje w trybie broker-only.

Broker (Alpaca paper) jest źródłem prawdy. Baza dopisuje historię i nie poprawia starych wierszy.
Lista GIELDA_KILL_SWITCH na koncie paper zostaje niezależnym wyłącznikiem: kasowanie wiersza
w bazie jej nie zdejmuje.

Hasło z DATABASE_URL nie trafia do config_json ani do raportu.
"""

from __future__ import annotations

import json
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Iterator

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    Integer,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    inspect,
    select,
    text,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from gielda_bot import __version__
from gielda_bot.config import (
    DD_KILL,
    MAX_GROSS,
    MAX_OPEN_RISK,
    MAX_POSITIONS,
    RISK_FRACTION,
    STRATEGY_VERSION,
    UNIVERSE,
)
from gielda_bot.state import ENTRY_PREFIX, EXIT_PREFIX, STOP_PREFIX

LOCK_KEY = 58201320
LOCK_STALE_AFTER = timedelta(hours=2)
SCHEMA_VERSION = 1


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class RunRow(Base):
    __tablename__ = "runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_uid: Mapped[str] = mapped_column(String(64), unique=True)
    phase: Mapped[str] = mapped_column(String(32))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    code_version: Mapped[str] = mapped_column(String(32))
    strategy_version: Mapped[str] = mapped_column(String(64))
    config_json: Mapped[str] = mapped_column(Text)
    exit_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")


class SignalRow(Base):
    __tablename__ = "signals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_uid: Mapped[str] = mapped_column(String(64))
    symbol: Mapped[str] = mapped_column(String(16))
    session_date: Mapped[str] = mapped_column(String(10))
    accepted: Mapped[bool] = mapped_column(Boolean)
    skip_reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class IntentRow(Base):
    __tablename__ = "order_intents"
    __table_args__ = (UniqueConstraint("client_order_id", name="uq_client_order_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    client_order_id: Mapped[str] = mapped_column(String(128))
    run_uid: Mapped[str] = mapped_column(String(64))
    symbol: Mapped[str] = mapped_column(String(16))
    session_date: Mapped[str] = mapped_column(String(10))
    kind: Mapped[str] = mapped_column(String(16))
    side: Mapped[str] = mapped_column(String(8))
    qty: Mapped[int] = mapped_column(Integer)
    stop_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    initial_risk_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(32))
    broker_order_id: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class FillRow(Base):
    __tablename__ = "fills"
    __table_args__ = (UniqueConstraint("broker_fill_id", name="uq_broker_fill"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    broker_fill_id: Mapped[str] = mapped_column(String(64))
    client_order_id: Mapped[str] = mapped_column(String(128))
    symbol: Mapped[str] = mapped_column(String(16))
    qty: Mapped[float] = mapped_column(Float)
    price: Mapped[float] = mapped_column(Float)
    filled_at: Mapped[str] = mapped_column(String(40))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PositionSnap(Base):
    __tablename__ = "position_snaps"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_uid: Mapped[str] = mapped_column(String(64))
    symbol: Mapped[str] = mapped_column(String(16))
    qty: Mapped[int] = mapped_column(Integer)
    avg_entry: Mapped[float] = mapped_column(Float)
    initial_risk_usd: Mapped[float] = mapped_column(Float)
    stop_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    stop_qty: Mapped[int] = mapped_column(Integer, default=0)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class EquitySnap(Base):
    __tablename__ = "equity_snaps"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_uid: Mapped[str] = mapped_column(String(64))
    cash: Mapped[float] = mapped_column(Float)
    equity: Mapped[float] = mapped_column(Float)
    external_flow: Mapped[float] = mapped_column(Float, default=0.0)
    synthetic: Mapped[float] = mapped_column(Float)
    hwm: Mapped[float] = mapped_column(Float)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class LockRow(Base):
    __tablename__ = "locks"

    name: Mapped[str] = mapped_column(String(64), primary_key=True)
    reason: Mapped[str] = mapped_column(Text)
    manual: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_on: Mapped[str] = mapped_column(String(10), default="")
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ReconcileRow(Base):
    __tablename__ = "reconcile_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_uid: Mapped[str] = mapped_column(String(64))
    ok: Mapped[bool] = mapped_column(Boolean)
    detail: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RunLock(Base):
    __tablename__ = "run_lock"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner: Mapped[str] = mapped_column(String(64))
    phase: Mapped[str] = mapped_column(String(32))
    acquired_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ReportRow(Base):
    __tablename__ = "reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(16))
    session_date: Mapped[str] = mapped_column(String(16))
    markdown: Mapped[str] = mapped_column(Text)
    html: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AlertRow(Base):
    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(128))
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SchemaVersion(Base):
    __tablename__ = "schema_version"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version: Mapped[int] = mapped_column(Integer)


def public_config() -> dict:
    """Parametry, które wolno zapisać. Bez kluczy i bez adresu bazy."""
    return {
        "code_version": __version__,
        "strategy_version": STRATEGY_VERSION,
        "universe": list(UNIVERSE),
        "risk_fraction": RISK_FRACTION,
        "max_positions": MAX_POSITIONS,
        "max_open_risk_existing": MAX_OPEN_RISK,
        "max_gross_existing": MAX_GROSS,
        "strict_open_risk": 0.01,
        "strict_gross_no_leverage": 1.0,
        "dd_kill": DD_KILL,
        "paper_only": True,
    }


def advisory_lock_statement() -> str:
    return "SELECT pg_try_advisory_lock(:key)"


def advisory_unlock_statement() -> str:
    return "SELECT pg_advisory_unlock(:key)"


def make_engine(url: str):
    kwargs = {"future": True, "pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    return create_engine(url, **kwargs)


class Store:
    def __init__(self, url: str):
        self.url = url
        self.engine = make_engine(url)
        self._sessions = sessionmaker(self.engine, expire_on_commit=False, future=True)
        self.owner = uuid.uuid4().hex
        self._pg_conn = None

    def migrate(self) -> int:
        Base.metadata.create_all(self.engine)
        with self.engine.begin() as conn:
            found = {column["name"] for column in inspect(conn).get_columns("runs")}
            if "notes" not in found:
                conn.execute(text("ALTER TABLE runs ADD COLUMN notes TEXT"))
            row = conn.execute(select(SchemaVersion.version).limit(1)).first()
            if row is None:
                conn.execute(text("INSERT INTO schema_version (version) VALUES (:v)"), {"v": SCHEMA_VERSION})
        return SCHEMA_VERSION

    @contextmanager
    def session(self) -> Iterator[Session]:
        db = self._sessions()
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def try_lock(self, phase: str) -> bool:
        if self.engine.dialect.name == "postgresql":
            self._pg_conn = self.engine.connect()
            locked = self._pg_conn.execute(text(advisory_lock_statement()), {"key": LOCK_KEY}).scalar()
            if not locked:
                self._pg_conn.close()
                self._pg_conn = None
                return False
            return True
        now = _utcnow()
        with self.session() as db:
            row = db.get(RunLock, 1)
            if row is None:
                db.add(RunLock(id=1, owner=self.owner, phase=phase, acquired_at=now))
                return True
            acquired = row.acquired_at
            if acquired.tzinfo is None:
                acquired = acquired.replace(tzinfo=timezone.utc)
            if row.owner == self.owner or now - acquired > LOCK_STALE_AFTER:
                row.owner = self.owner
                row.phase = phase
                row.acquired_at = now
                return True
            return False

    def unlock(self) -> None:
        if self._pg_conn is not None:
            self._pg_conn.execute(text(advisory_unlock_statement()), {"key": LOCK_KEY})
            self._pg_conn.close()
            self._pg_conn = None
            return
        with self.session() as db:
            row = db.get(RunLock, 1)
            if row is not None and row.owner == self.owner:
                db.delete(row)

    def start_run(self, phase: str, run_uid: str | None = None) -> str:
        run_uid = run_uid or uuid.uuid4().hex
        with self.session() as db:
            db.add(
                RunRow(
                    run_uid=run_uid,
                    phase=phase,
                    started_at=_utcnow(),
                    code_version=__version__,
                    strategy_version=STRATEGY_VERSION,
                    config_json=json.dumps(public_config(), sort_keys=True),
                    notes="",
                )
            )
        return run_uid

    def finish_run(self, run_uid: str, exit_code: int, notes: str) -> None:
        with self.session() as db:
            row = db.scalars(select(RunRow).where(RunRow.run_uid == run_uid)).one()
            row.finished_at = _utcnow()
            row.exit_code = exit_code
            row.notes = notes[:4000]

    def add_signal(self, run_uid: str, symbol: str, session_date: str, accepted: bool, skip_reason: str) -> None:
        with self.session() as db:
            db.add(
                SignalRow(
                    run_uid=run_uid,
                    symbol=symbol[:16],
                    session_date=session_date,
                    accepted=accepted,
                    skip_reason=skip_reason[:500],
                    created_at=_utcnow(),
                )
            )

    def record_intent(
        self,
        *,
        run_uid: str,
        client_order_id: str,
        symbol: str,
        session_date: str,
        kind: str,
        side: str,
        qty: int,
        stop_price: float | None,
        initial_risk_usd: float | None,
        status: str = "pending",
    ) -> IntentRow:
        """Dopisz intencję. Ten sam client_order_id zwraca istniejący wiersz i nic w nim nie zmienia."""
        with self.session() as db:
            existing = db.scalars(
                select(IntentRow).where(IntentRow.client_order_id == client_order_id)
            ).first()
            if existing is not None:
                return existing
            row = IntentRow(
                client_order_id=client_order_id,
                run_uid=run_uid,
                symbol=symbol,
                session_date=session_date,
                kind=kind,
                side=side,
                qty=qty,
                stop_price=stop_price,
                initial_risk_usd=initial_risk_usd,
                status=status,
                broker_order_id="",
                created_at=_utcnow(),
            )
            db.add(row)
            try:
                db.flush()
            except IntegrityError:
                db.rollback()
                return db.scalars(
                    select(IntentRow).where(IntentRow.client_order_id == client_order_id)
                ).one()
            return row

    def mark_intent(self, client_order_id: str, status: str, broker_order_id: str = "") -> None:
        """Status idzie tylko do przodu. Ilość i ryzyko początkowe zostają."""
        order = {"pending": 0, "sent": 1, "accepted": 2, "partial": 3, "filled": 4, "rejected": 4, "cancelled": 4, "unknown": 3}
        with self.session() as db:
            row = db.scalars(select(IntentRow).where(IntentRow.client_order_id == client_order_id)).first()
            if row is None:
                return
            if order.get(status, 0) < order.get(row.status, 0) and status not in ("unknown", "rejected", "cancelled"):
                return
            if row.status in ("filled", "rejected", "cancelled") and status != row.status:
                return
            row.status = status
            if broker_order_id and not row.broker_order_id:
                row.broker_order_id = broker_order_id

    def add_fill(self, *, broker_fill_id: str, client_order_id: str, symbol: str, qty: float, price: float, filled_at: str) -> FillRow:
        with self.session() as db:
            existing = db.scalars(select(FillRow).where(FillRow.broker_fill_id == broker_fill_id)).first()
            if existing is not None:
                return existing
            row = FillRow(
                broker_fill_id=broker_fill_id,
                client_order_id=client_order_id,
                symbol=symbol,
                qty=qty,
                price=price,
                filled_at=filled_at,
                recorded_at=_utcnow(),
            )
            db.add(row)
            try:
                db.flush()
            except IntegrityError:
                db.rollback()
                return db.scalars(select(FillRow).where(FillRow.broker_fill_id == broker_fill_id)).one()
            return row

    def set_lock(self, name: str, reason: str, *, manual: bool, expires_on: str = "") -> None:
        with self.session() as db:
            row = db.get(LockRow, name)
            if row is None:
                db.add(
                    LockRow(
                        name=name,
                        reason=reason,
                        manual=manual,
                        created_at=_utcnow(),
                        expires_on=expires_on,
                        released_at=None,
                    )
                )
                return
            if row.released_at is None:
                return
            row.reason = reason
            row.manual = manual
            row.created_at = _utcnow()
            row.expires_on = expires_on
            row.released_at = None

    def release_lock(self, name: str, *, allow_manual: bool) -> bool:
        with self.session() as db:
            row = db.get(LockRow, name)
            if row is None or row.released_at is not None:
                return False
            if row.manual and not allow_manual:
                return False
            row.released_at = _utcnow()
            return True

    def active_lock_reasons(self, today: str) -> list[str]:
        reasons = []
        with self.session() as db:
            rows = db.scalars(select(LockRow)).all()
            for row in rows:
                if row.released_at is not None:
                    continue
                reasons.append(f"{row.name}: {row.reason}")
        return reasons

    def release_expired(self, today: str) -> None:
        """Zdejmij blokadę dnia albo tygodnia dopiero po czystym sprawdzeniu stanu.

        Blokady ręczne (obsunięcie, awaria krytyczna) tu nie spadają.
        """
        with self.session() as db:
            rows = db.scalars(select(LockRow)).all()
            for row in rows:
                if row.released_at is not None or row.manual:
                    continue
                if row.expires_on and row.expires_on <= today:
                    row.released_at = _utcnow()

    def last_position_qtys(self) -> tuple[datetime | None, dict[str, int] | None]:
        """None zamiast słownika oznacza, że zrzutu jeszcze nie było. Pusty słownik = świadomie zero pozycji."""
        with self.session() as db:
            latest = db.scalars(select(PositionSnap).order_by(PositionSnap.id.desc())).first()
            if latest is None:
                return None, None
            rows = db.scalars(select(PositionSnap).where(PositionSnap.run_uid == latest.run_uid)).all()
            return latest.recorded_at, {row.symbol: row.qty for row in rows if row.symbol}

    def save_positions(self, run_uid: str, lots, stops: dict) -> None:
        now = _utcnow()
        with self.session() as db:
            if not lots:
                db.add(
                    PositionSnap(
                        run_uid=run_uid,
                        symbol="",
                        qty=0,
                        avg_entry=0,
                        initial_risk_usd=0,
                        stop_price=None,
                        stop_qty=0,
                        recorded_at=now,
                    )
                )
                return
            for lot in lots:
                stop = stops.get(lot.symbol)
                db.add(
                    PositionSnap(
                        run_uid=run_uid,
                        symbol=lot.symbol,
                        qty=lot.qty,
                        avg_entry=lot.entry,
                        initial_risk_usd=lot.risk_usd,
                        stop_price=None if stop is None else stop.stop_price,
                        stop_qty=0 if stop is None else stop.qty,
                        recorded_at=now,
                    )
                )

    def save_equity(self, run_uid: str, cash: float, equity: float, external_flow: float, synthetic: float, hwm: float) -> None:
        with self.session() as db:
            db.add(
                EquitySnap(
                    run_uid=run_uid,
                    cash=cash,
                    equity=equity,
                    external_flow=external_flow,
                    synthetic=synthetic,
                    hwm=hwm,
                    recorded_at=_utcnow(),
                )
            )

    def save_report(self, kind: str, session_date: str, markdown: str, html: str) -> None:
        with self.session() as db:
            db.add(
                ReportRow(
                    kind=kind,
                    session_date=session_date,
                    markdown=markdown,
                    html=html,
                    created_at=_utcnow(),
                )
            )

    def remember_alert(self, fingerprint: str, when: datetime) -> None:
        with self.session() as db:
            db.add(AlertRow(fingerprint=fingerprint[:128], sent_at=when))

    def recent_alert(self, fingerprint: str, since: datetime) -> bool:
        with self.session() as db:
            row = db.scalars(
                select(AlertRow)
                .where(AlertRow.fingerprint == fingerprint)
                .where(AlertRow.sent_at >= since)
            ).first()
            return row is not None

    def latest_hwm(self) -> float | None:
        with self.session() as db:
            row = db.scalars(select(EquitySnap).order_by(EquitySnap.id.desc())).first()
            return None if row is None else row.hwm

    def add_reconcile(self, run_uid: str, ok: bool, detail: str) -> None:
        with self.session() as db:
            db.add(ReconcileRow(run_uid=run_uid, ok=ok, detail=detail[:2000], created_at=_utcnow()))


def _as_utc(moment: datetime | None) -> datetime | None:
    if moment is None:
        return None
    if moment.tzinfo is None:
        return moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def net_broker_qty_since(orders: list[dict], symbol: str, since: datetime) -> int | None:
    """Ile sztuk przybyło albo ubyło po czasie zrzutu, według zleceń bota na Alpaca.

    None oznacza, że nie da się tego policzyć (złe daty). Sprzedaż jest ujemna.
    """
    since = _as_utc(since)
    total = 0
    saw = False
    for order in orders:
        cid = order.get("client_order_id") or ""
        pieces = [order]
        if cid.startswith((ENTRY_PREFIX, EXIT_PREFIX, STOP_PREFIX)):
            pieces = [order]
        else:
            pieces = []
        for leg in order.get("legs") or []:
            pieces.append(leg)
        for piece in pieces:
            piece_symbol = piece.get("symbol") or order.get("symbol") or ""
            if piece_symbol != symbol:
                continue
            filled = piece.get("filled_qty")
            when_text = piece.get("filled_at")
            if not filled or not when_text:
                continue
            try:
                qty = int(round(float(filled)))
                when = datetime.fromisoformat(str(when_text).replace("Z", "+00:00"))
            except (TypeError, ValueError):
                return None
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            if since is not None and when <= since:
                continue
            saw = True
            side = (piece.get("side") or "").lower()
            total += qty if side == "buy" else -qty
    if not saw:
        return 0
    return total


class SessionBridge:
    """Podpięcie bazy pod jedną sesję. Bez adresu jest pusta i niczego nie blokuje."""

    def __init__(self):
        self.active = False
        self.locked = False
        self.store: Store | None = None
        self.run_uid = ""
        self.problems: list[str] = []
        self.mode = "broker-only"

    @classmethod
    def open(cls, settings, phase: str, run_id: str | None = None) -> "SessionBridge":
        bridge = cls()
        bridge.run_uid = run_id or ""
        url = getattr(settings, "database_url", None)
        if not url:
            return bridge
        bridge.mode = "database"
        try:
            store = Store(url)
            store.migrate()
            bridge.store = store
            bridge.active = True
            if not store.try_lock(phase):
                bridge.problems.append(
                    "Inna kopia bota trzyma blokadę bazy. Nowe wejścia wstrzymane, żeby nie zdublować zlecenia."
                )
                return bridge
            bridge.locked = True
            bridge.run_uid = store.start_run(phase, run_uid=run_id)
        except Exception as exc:
            bridge.problems.append(
                "Baza danych jest ustawiona, ale nie dało się jej otworzyć. "
                "Nowe wejścia wstrzymane. Stopy na Alpaca zostają. "
                + type(exc).__name__
            )
            bridge.active = False
            bridge.store = None
        return bridge

    def reconcile(self, lots, orders: list[dict]) -> list[str]:
        if not self.locked or self.store is None or not self.run_uid:
            return []
        since, previous = self.store.last_position_qtys()
        current = {lot.symbol: lot.qty for lot in lots}
        if previous is None:
            self.store.add_reconcile(self.run_uid, True, "Pierwszy zapis. Przyjmuję stan brokera.")
            return []
        problems = []
        for symbol in sorted(set(previous) | set(current)):
            before = previous.get(symbol, 0)
            after = current.get(symbol, 0)
            if before == after:
                continue
            explained = net_broker_qty_since(orders, symbol, since or _utcnow())
            if explained is None or before + explained != after:
                problems.append(
                    f"Rozjazd bazy i brokera na {symbol}: baza {before} szt., broker {after} szt. "
                    "Nie potrafię tego wyjaśnić zleceniami. Nowe wejścia wstrzymane."
                )
        if problems:
            self.store.set_lock("reconcile", " | ".join(problems), manual=True)
            self.store.add_reconcile(self.run_uid, False, " | ".join(problems))
        else:
            self.store.add_reconcile(self.run_uid, True, "Stan bazy zgadza się z brokerem albo różnicę widać w zleceniach.")
        return problems

    def finish(self, snap, plan, exit_code: int) -> None:
        if not self.locked or self.store is None or not self.run_uid:
            return
        store = self.store
        session_day = snap.today.isoformat()
        for note in getattr(plan, "notes", []):
            symbol = note.split(":", 1)[0].strip()
            if symbol.isalpha() and symbol.isupper():
                accepted = "wejście long" in note
                store.add_signal(self.run_uid, symbol, session_day, accepted, "" if accepted else note)
        for planned in getattr(plan, "orders", []):
            payload = planned.payload
            stop = None
            if payload.get("stop_loss"):
                stop = float(payload["stop_loss"]["stop_price"])
            elif payload.get("stop_price"):
                stop = float(payload["stop_price"])
            store.record_intent(
                run_uid=self.run_uid,
                client_order_id=str(payload.get("client_order_id") or ""),
                symbol=str(payload.get("symbol") or ""),
                session_date=session_day,
                kind=planned.kind,
                side=str(payload.get("side") or ""),
                qty=int(payload.get("qty") or 0),
                stop_price=stop,
                initial_risk_usd=None,
                status="pending" if getattr(snap, "window_ok", False) else "planned",
            )
        store.save_positions(self.run_uid, snap.recon.open_lots, snap.recon.stops)
        equity = float(snap.equity or 0)
        synthetic = getattr(snap, "synthetic_equity", None)
        if synthetic is None:
            synthetic = equity
        flow = float(getattr(snap, "external_flow", 0.0) or 0.0)
        peak = store.latest_hwm()
        hwm = synthetic if peak is None else max(peak, synthetic)
        store.save_equity(self.run_uid, float(snap.cash or 0), equity, flow, synthetic, hwm)
        store.finish_run(self.run_uid, exit_code, " | ".join(getattr(plan, "reasons", [])[:8]))

    def close(self) -> None:
        if self.store is not None and self.locked:
            self.store.unlock()
            self.locked = False
        elif self.store is not None and self.store._pg_conn is not None:
            self.store.unlock()
