"""PLAY POINT — CSV/Excel-friendly reports from live data."""
from __future__ import annotations

import csv
import io
from datetime import datetime, timezone

from sqlalchemy import func, select

from app.models import Order, Transaction, User, WalletLedger


def _to_csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    if not rows:
        return ""
    writer = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue()


async def orders_csv(session, *, status: str | None = None, kind: str | None = None) -> str:
    stmt = select(Order).order_by(Order.id.desc())
    if status:
        stmt = stmt.where(Order.status == status)
    if kind:
        stmt = stmt.where(Order.kind == kind)
    orders = (await session.execute(stmt)).scalars().all()
    return _to_csv([
        {
            "order_number": o.order_number,
            "user_id": o.user_id,
            "kind": o.kind,
            "category": o.category or "",
            "quantity": str(o.quantity),
            "unit_price": str(o.unit_price or ""),
            "total_amount": str(o.total_amount),
            "status": o.status,
            "payment_reference": o.payment_reference or "",
            "created_at": o.created_at.isoformat(),
        }
        for o in orders
    ])


async def transactions_csv(session) -> str:
    txns = (await session.execute(
        select(Transaction).order_by(Transaction.id.desc())
    )).scalars().all()
    return _to_csv([
        {
            "transaction_id": t.transaction_id,
            "user_id": t.user_id,
            "kind": t.kind,
            "amount": str(t.amount),
            "status": t.status,
            "order_id": t.order_id or "",
            "created_at": t.created_at.isoformat(),
        }
        for t in txns
    ])


async def users_csv(session) -> str:
    users = (await session.execute(select(User).order_by(User.id))).scalars().all()
    return _to_csv([
        {
            "telegram_id": u.telegram_id,
            "username": u.username or "",
            "first_name": u.first_name or "",
            "language": u.language,
            "status": u.status,
            "created_at": u.created_at.isoformat(),
        }
        for u in users
    ])


async def daily_report(session, day: datetime) -> dict:
    start = day.replace(hour=0, minute=0, second=0, microsecond=0)
    end = start.replace(hour=23, minute=59, second=59)
    orders = (await session.execute(
        select(func.count(Order.id)).where(
            Order.created_at >= start, Order.created_at <= end
        )
    )).scalar_one()
    completed = (await session.execute(
        select(func.count(Order.id)).where(
            Order.created_at >= start, Order.created_at <= end,
            Order.status == "completed",
        )
    )).scalar_one()
    volume = (await session.execute(
        select(func.coalesce(func.sum(Order.total_amount), 0)).where(
            Order.created_at >= start, Order.created_at <= end,
            Order.status == "completed",
        )
    )).scalar_one()
    new_users = (await session.execute(
        select(func.count(User.id)).where(
            User.created_at >= start, User.created_at <= end
        )
    )).scalar_one()
    return {
        "date": start.date().isoformat(),
        "orders": int(orders),
        "completed_orders": int(completed),
        "completed_volume_bdt": float(volume),
        "new_users": int(new_users),
    }


async def monthly_report(session, year: int, month: int) -> dict:
    start = datetime(year, month, 1, tzinfo=timezone.utc)
    end = datetime(year + (month == 12), month % 12 + 1, 1, tzinfo=timezone.utc)
    orders = (await session.execute(
        select(func.count(Order.id)).where(
            Order.created_at >= start, Order.created_at < end
        )
    )).scalar_one()
    completed = (await session.execute(
        select(func.count(Order.id)).where(
            Order.created_at >= start, Order.created_at < end,
            Order.status == "completed",
        )
    )).scalar_one()
    volume = (await session.execute(
        select(func.coalesce(func.sum(Order.total_amount), 0)).where(
            Order.created_at >= start, Order.created_at < end,
            Order.status == "completed",
        )
    )).scalar_one()
    return {
        "month": f"{year}-{month:02d}",
        "orders": int(orders),
        "completed_orders": int(completed),
        "completed_volume_bdt": float(volume),
    }
