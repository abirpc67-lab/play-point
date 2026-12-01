"""PLAY POINT — admin service: roles, permissions, audit, dashboard stats.

Bootstrap super admins come from ``ADMIN_IDS`` in settings — they always
have every permission. Other admins live in the database with roles.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import func, select

from app.config import get_settings
from app.models import (
    ROLE_NAMES,
    ROLE_PERMISSIONS,
    PERMISSIONS,
    ActivityLog,
    Admin,
    AdminRole,
    CancellationRequest,
    DepositRequest,
    Order,
    Permission,
    Role,
    RolePermission,
    SystemSetting,
    Transaction,
    User,
    WalletLedger,
    WithdrawalRequest,
)
from app.security import PermissionDeniedError, ValidationError
from app.utils import utcnow


async def ensure_roles_exist(session) -> None:
    """Create the 5 roles + all permissions + their mapping if missing."""
    existing_roles = {
        r.name for r in (await session.execute(select(Role))).scalars().all()
    }
    for name in ROLE_NAMES:
        if name not in existing_roles:
            session.add(Role(name=name, description=f"{name} role"))
    existing_perms = {
        p.code for p in (await session.execute(select(Permission))).scalars().all()
    }
    for code in PERMISSIONS:
        if code not in existing_perms:
            session.add(Permission(code=code, description=code))
    await session.flush()
    roles = {r.name: r.id for r in (await session.execute(select(Role))).scalars().all()}
    perms = {p.code: p.id for p in (await session.execute(select(Permission))).scalars().all()}
    existing_links = {
        (rp.role_id, rp.permission_id)
        for rp in (await session.execute(select(RolePermission))).scalars().all()
    }
    for role_name, codes in ROLE_PERMISSIONS.items():
        for code in codes:
            link = (roles[role_name], perms[code])
            if link not in existing_links:
                session.add(RolePermission(role_id=link[0], permission_id=link[1]))
    await session.commit()


async def bootstrap_super_admin(session, telegram_id: int) -> Admin:
    """Make a bootstrap super admin (from ADMIN_IDS) if not present."""
    await ensure_roles_exist(session)
    user = await session.execute(select(User).where(User.telegram_id == telegram_id))
    user = user.scalar_one_or_none()
    if user is None:
        user = User(telegram_id=telegram_id, status="active")
        session.add(user)
        await session.flush()
    result = await session.execute(select(Admin).where(Admin.user_id == user.id))
    admin = result.scalar_one_or_none()
    if admin is None:
        admin = Admin(user_id=user.id, added_by=telegram_id)
        session.add(admin)
        await session.flush()
    role = (await session.execute(select(Role).where(Role.name == "super_admin"))).scalar_one()
    link = await session.execute(
        select(AdminRole).where(
            AdminRole.admin_id == admin.id, AdminRole.role_id == role.id
        )
    )
    if link.scalar_one_or_none() is None:
        session.add(AdminRole(admin_id=admin.id, role_id=role.id))
    await session.commit()
    return admin


async def is_admin(session, telegram_id: int) -> bool:
    if telegram_id in get_settings().admin_ids:
        return True
    result = await session.execute(
        select(Admin).join(User, Admin.user_id == User.id)
        .where(User.telegram_id == telegram_id)
    )
    return result.scalar_one_or_none() is not None


async def get_admin_role_names(session, telegram_id: int) -> list[str]:
    if telegram_id in get_settings().admin_ids:
        return ["super_admin"]
    result = await session.execute(
        select(Role.name)
        .join(AdminRole, AdminRole.role_id == Role.id)
        .join(Admin, Admin.id == AdminRole.admin_id)
        .join(User, User.id == Admin.user_id)
        .where(User.telegram_id == telegram_id)
    )
    return list(result.scalars().all())


async def has_permission(session, telegram_id: int, code: str) -> bool:
    if telegram_id in get_settings().admin_ids:
        return True
    roles = await get_admin_role_names(session, telegram_id)
    for role in roles:
        if code in ROLE_PERMISSIONS.get(role, []):
            return True
    return False


async def require_permission(session, telegram_id: int, code: str) -> None:
    if not await has_permission(session, telegram_id, code):
        raise PermissionDeniedError(f"missing permission: {code}")


async def grant_role(
    session, target_telegram_id: int, role_name: str, granted_by: int | None = None,
) -> Admin:
    """Grant a role to a Telegram user, creating the user row first when
    it does not exist yet (owner order 30 Nov 22:28 — the old code raised
    'user not found', which surfaced on the web dashboard as an Internal
    Server Error when granting a role to someone who had never started
    the bot). The new user row mirrors the bootstrap pattern; the admin
    row records who granted it."""
    if role_name not in ROLE_NAMES:
        raise ValidationError(f"unknown role: {role_name}")
    user = (await session.execute(
        select(User).where(User.telegram_id == target_telegram_id)
    )).scalar_one_or_none()
    if user is None:
        user = User(telegram_id=target_telegram_id, status="active")
        session.add(user)
        await session.flush()
    admin = (await session.execute(
        select(Admin).where(Admin.user_id == user.id)
    )).scalar_one_or_none()
    if admin is None:
        admin = Admin(user_id=user.id, added_by=granted_by if granted_by is not None else target_telegram_id)
        session.add(admin)
        await session.flush()
    role = (await session.execute(
        select(Role).where(Role.name == role_name)
    )).scalar_one()
    link = (await session.execute(
        select(AdminRole).where(
            AdminRole.admin_id == admin.id, AdminRole.role_id == role.id
        )
    )).scalar_one_or_none()
    if link is None:
        session.add(AdminRole(admin_id=admin.id, role_id=role.id))
    await session.commit()
    return admin


async def audit(session, user_id: int | None, action: str, details: str = "") -> None:
    session.add(ActivityLog(user_id=user_id, action=action, details=details))
    await session.commit()


async def admin_telegram_ids(session) -> set[int]:
    """Every Telegram ID that must get admin notifications: the env
    ADMIN_IDS plus every admin in the admins table. Owner order 1 Dec
    2026 — a new order must notify him AND the other admin (Faihan).
    Previously notify_admins only used the env list, so Faihan (Super
    Admin in the DB since 30 Nov) got nothing."""
    ids = set(get_settings().admin_ids)
    rows = (await session.execute(
        select(User.telegram_id).join(Admin, Admin.user_id == User.id)
    )).scalars().all()
    ids.update(rows)
    return ids


async def get_setting(session, key: str, default: str = "") -> str:
    result = await session.execute(
        select(SystemSetting).where(SystemSetting.key == key)
    )
    row = result.scalar_one_or_none()
    return row.value if row else default


async def get_fee(session) -> "Decimal":
    """Transaction fee in BDT (smart batch 2 #26). Default 0 — the admin
    sets it on the System Settings page; the bot shows and applies it
    on buy/sell confirms only when it is above zero."""
    from decimal import Decimal  # noqa: PLC0415

    try:
        return max(Decimal("0"), Decimal(await get_setting(session, "fee_bdt", "0")))
    except Exception:
        return Decimal("0")


async def maybe_auto_suspend(session, user_id: int, reviewer_tid: int) -> bool:
    """Smart batch 2 #23: 3 rejected payments (deposit / withdrawal /
    order) → auto-suspend the user and log it. Returns True when the
    user was suspended by this call. Free-account rejects are NOT
    payments and never count."""
    from app.services import users as users_svc  # noqa: PLC0415

    rejected = 0
    for model in (DepositRequest, WithdrawalRequest, Order):
        rejected += (await session.execute(
            select(func.count()).select_from(model).where(
                model.user_id == user_id, model.status == "rejected")
        )).scalar_one()
    if rejected < 3:
        return False
    user = await session.get(User, user_id)
    if user is None or user.status != "active":
        return False
    await users_svc.suspend_user(session, user_id, "auto: 3 rejected payments")
    await audit(session, reviewer_tid, "user.auto_suspend",
                f"user={user_id} rejected_payments={rejected}")
    return True


async def set_setting(session, key: str, value: str, description: str = "") -> None:
    result = await session.execute(
        select(SystemSetting).where(SystemSetting.key == key)
    )
    row = result.scalar_one_or_none()
    if row is None:
        session.add(SystemSetting(key=key, value=value, description=description))
    else:
        row.value = value
    await session.commit()


async def maintenance_enabled(session) -> bool:
    value = await get_setting(session, "maintenance_mode", "false")
    return value.strip().lower() in ("1", "true", "yes", "on")


async def admin_stats(session) -> dict:
    """All numbers from live queries — never invented."""
    now = utcnow()
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    async def count(stmt):
        return int((await session.execute(stmt)).scalar_one())

    total_users = await count(select(func.count(User.id)))
    active_users = await count(
        select(func.count(User.id)).where(User.status == "active")
    )
    total_orders = await count(select(func.count(Order.id)))
    pending_orders = await count(
        select(func.count(Order.id)).where(Order.status.in_(["pending", "under_review"]))
    )
    completed_orders = await count(
        select(func.count(Order.id)).where(Order.status == "completed")
    )
    cancelled_orders = await count(
        select(func.count(Order.id)).where(Order.status == "cancelled")
    )
    buy_orders = await count(select(func.count(Order.id)).where(Order.kind == "buy"))
    sell_orders = await count(
        select(func.count(Order.id)).where(Order.kind.in_(["sell", "quick_sell"]))
    )
    pending_deposits = await count(
        select(func.count(DepositRequest.id)).where(DepositRequest.status == "pending")
    )
    pending_withdrawals = await count(
        select(func.count(WithdrawalRequest.id)).where(WithdrawalRequest.status == "pending")
    )
    credits = (await session.execute(
        select(func.coalesce(func.sum(WalletLedger.amount), 0)).where(
            WalletLedger.entry_type == "credit",
            WalletLedger.kind.in_(["deposit", "sell_credit", "refund", "adjustment"]),
        )
    )).scalar_one()
    debits = (await session.execute(
        select(func.coalesce(func.sum(WalletLedger.amount), 0)).where(
            WalletLedger.entry_type == "debit",
            WalletLedger.kind.in_(["withdrawal", "refund", "adjustment"]),
        )
    )).scalar_one()
    daily_orders = await count(
        select(func.count(Order.id)).where(Order.created_at >= day_start)
    )
    monthly_orders = await count(
        select(func.count(Order.id)).where(Order.created_at >= month_start)
    )
    pending_cancellations = await count(
        select(func.count(CancellationRequest.id)).where(
            CancellationRequest.status == "pending"
        )
    )
    return {
        "users": total_users,
        "active_users": active_users,
        "orders": total_orders,
        "pending_orders": pending_orders,
        "completed_orders": completed_orders,
        "cancelled_orders": cancelled_orders,
        "buy_orders": buy_orders,
        "sell_orders": sell_orders,
        "pending_deposits": pending_deposits,
        "pending_withdrawals": pending_withdrawals,
        "total_credits": float(credits),
        "total_debits": float(debits),
        "daily_orders": daily_orders,
        "monthly_orders": monthly_orders,
        "pending_cancellations": pending_cancellations,
    }
