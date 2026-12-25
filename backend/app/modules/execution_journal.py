from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from typing import Dict, List, Optional

from sqlalchemy.orm import Session

from backend.app.db.models import DecisionLock, ExecutionOrder, Instrument, Position, ReconciliationFlag


@dataclass(frozen=True)
class FillResult:
    order_id: int
    ordered_qty: int
    filled_qty: int
    open_qty: int
    status: str
    duplicate_skipped: bool = False


def record_manual_fill(
    db: Session,
    *,
    decision_lock_id: Optional[int],
    ordered_qty: int,
    filled_qty: int,
    avg_fill_price: float,
    broker: str,
    instrument_id: Optional[int] = None,
    side: Optional[str] = None,
    existing_order_id: Optional[int] = None,
) -> FillResult:
    """Record a full or partial manual execution and update DecisionLock status."""
    if ordered_qty <= 0 or filled_qty < 0 or filled_qty > ordered_qty:
        raise ValueError("Invalid ordered_qty/filled_qty values.")

    if existing_order_id is not None:
        order = db.get(ExecutionOrder, existing_order_id)
        if order is None:
            raise ValueError(f"ExecutionOrder {existing_order_id} not found.")
        if order.filled_qty == filled_qty and order.avg_fill_price == avg_fill_price:
            return FillResult(
                order_id=order.id,
                ordered_qty=order.ordered_qty,
                filled_qty=order.filled_qty,
                open_qty=order.ordered_qty - order.filled_qty,
                status=order.status,
                duplicate_skipped=True,
            )
        order.filled_qty = filled_qty
        order.avg_fill_price = avg_fill_price
    else:
        # Simple duplicate guard for identical lock+broker+qty+price
        if decision_lock_id is not None:
            dup = (
                db.query(ExecutionOrder)
                .filter(
                    ExecutionOrder.decision_lock_id == decision_lock_id,
                    ExecutionOrder.broker == broker,
                    ExecutionOrder.filled_qty == filled_qty,
                    ExecutionOrder.avg_fill_price == avg_fill_price,
                )
                .first()
            )
            if dup is not None:
                return FillResult(
                    order_id=dup.id,
                    ordered_qty=dup.ordered_qty,
                    filled_qty=dup.filled_qty,
                    open_qty=dup.ordered_qty - dup.filled_qty,
                    status=dup.status,
                    duplicate_skipped=True,
                )
        resolved_instrument_id = instrument_id
        resolved_side = side
        if decision_lock_id is not None:
            lock = db.get(DecisionLock, decision_lock_id)
            if lock is not None:
                if resolved_instrument_id is None:
                    resolved_instrument_id = lock.instrument_id
                if resolved_side is None:
                    resolved_side = "SELL" if lock.action in ("EXIT", "SELL_ON_RISE", "SL_EXIT") else "BUY"
        if resolved_instrument_id is None:
            raise ValueError("instrument_id is required when decision_lock_id is not provided.")
        if resolved_side is None:
            resolved_side = "BUY"

        order = ExecutionOrder(
            decision_lock_id=decision_lock_id,
            instrument_id=resolved_instrument_id,
            side=resolved_side,
            ordered_qty=ordered_qty,
            filled_qty=filled_qty,
            avg_fill_price=avg_fill_price,
            broker=broker,
            status="PARTIAL" if 0 < filled_qty < ordered_qty else ("FILLED" if filled_qty == ordered_qty else "PENDING"),
        )
        db.add(order)

    if filled_qty == ordered_qty:
        order.status = "FILLED"
        if decision_lock_id is not None:
            lock = db.get(DecisionLock, decision_lock_id)
            if lock is not None:
                lock.status = "EXECUTED"
    elif filled_qty > 0:
        order.status = "PARTIAL"
    else:
        order.status = "PENDING"

    db.commit()
    db.refresh(order)
    return FillResult(
        order_id=order.id,
        ordered_qty=order.ordered_qty,
        filled_qty=order.filled_qty,
        open_qty=order.ordered_qty - order.filled_qty,
        status=order.status,
    )


def reconcile_broker_csv(db: Session, csv_text: str, broker: Optional[str] = None) -> List[ReconciliationFlag]:
    """Compare personal broker holdings CSV against Position table and flag mismatches."""
    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    csv_qty: Dict[str, int] = {}
    for row in reader:
        norm = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
        sym = norm.get("symbol", "").upper()
        if not sym:
            continue
        qty = int(float(norm.get("qty", "0") or 0))
        csv_qty[sym] = csv_qty.get(sym, 0) + qty

    # Map current open DB positions
    db_qty: Dict[str, int] = {}
    rows = (
        db.query(Position, Instrument)
        .join(Instrument, Position.instrument_id == Instrument.id)
        .filter(Position.status == "OPEN")
        .all()
    )
    for pos, inst in rows:
        db_qty[inst.symbol.upper()] = db_qty.get(inst.symbol.upper(), 0) + pos.qty

    flags: List[ReconciliationFlag] = []
    all_symbols = sorted(set(csv_qty.keys()) | set(db_qty.keys()))
    for sym in all_symbols:
        broker_q = csv_qty.get(sym, 0)
        local_q = db_qty.get(sym, 0)
        if broker_q != local_q:
            if local_q == 0 and broker_q > 0:
                reason = f"UNEXPECTED_HOLDING: broker CSV has {broker_q} qty, DB has 0."
            elif broker_q == 0 and local_q > 0:
                reason = f"MISSING_IN_BROKER: DB has {local_q} qty, broker CSV has 0."
            else:
                reason = f"QTY_MISMATCH: broker CSV has {broker_q} qty, DB has {local_q}."
            flag = ReconciliationFlag(
                symbol=sym,
                flag_type=(
                    "UNEXPECTED_HOLDING"
                    if local_q == 0 and broker_q > 0
                    else ("MISSING_IN_CSV" if broker_q == 0 and local_q > 0 else "QTY_MISMATCH")
                ),
                expected_qty=local_q,
                csv_qty=broker_q,
                broker=broker,
                details=reason,
                resolved=False,
            )
            db.add(flag)
            flags.append(flag)

    if flags:
        db.commit()
        for f in flags:
            db.refresh(f)
    return flags