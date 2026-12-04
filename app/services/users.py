"""PLAY POINT — user service."""
from __future__ import annotations

from sqlalchemy import func, or_, select

from app.models import Referral, User, Wallet
from app.security import SuspendedError, ValidationError
from app.utils import utcnow


class InsufficientFundsError(ValueError):
    pass


async def get_user_by_telegram(session, telegram_id: int) -> User | None:
    result = await session.execute(
        select(User).where(User.telegram_id == telegram_id)
    )
    return result.scalar_one_or_none()


async def get_or_create_user(
    session,
    telegram_id: int,
    username: str | None = None,
    first_name: str | None = None,
    referrer_telegram_id: int | None = None,
    default_language: str = "en",
) -> tuple[User, bool]:
    """Return (user, created?). A wallet is created with every new user."""
    user = await get_user_by_telegram(session, telegram_id)
    if user is not None:
        user.last_seen_at = utcnow()
        if username is not None:
            user.username = username
        if first_name is not None:
            user.first_name = first_name
        await session.commit()
        return user, False

    referrer_id = None
    if referrer_telegram_id and referrer_telegram_id != telegram_id:
        referrer = await get_user_by_telegram(session, referrer_telegram_id)
        if referrer is not None:
            referrer_id = referrer.id

    user = User(
        telegram_id=telegram_id,
        username=username,
        first_name=first_name,
        language=default_language,
        status="active",
        referrer_id=referrer_id,
        last_seen_at=utcnow(),
    )
    session.add(user)
    await session.flush()  # get user.id
    session.add(Wallet(user_id=user.id))
    if referrer_id is not None:
        session.add(Referral(referrer_id=referrer_id, referred_id=user.id))
    await session.commit()
    return user, True


async def apply_referral(session, telegram_id: int, referrer_id: int) -> bool:
    """Attach a referrer to an EXISTING user (the /start ref_ payload).

    Used when the referral could not be applied at creation — e.g. the
    user hit the force-join gate first and only verified later (audit
    fix 4 Dec 2026: the payload used to be silently lost). Returns True
    when the referral was recorded. Never overwrites an existing
    referrer, never self-refers, never duplicates the Referral row.
    """
    user = await get_user_by_telegram(session, telegram_id)
    if user is None or user.referrer_id is not None:
        return False
    if referrer_id == telegram_id:
        return False
    ref_user = await get_user_by_telegram(session, referrer_id)
    if ref_user is None or ref_user.id == user.id:
        return False
    user.referrer_id = ref_user.id
    session.add(Referral(referrer_id=ref_user.id, referred_id=user.id))
    await session.commit()
    return True


async def set_language(session, user: User, lang: str) -> User:
    if lang not in ("bn", "en"):
        raise ValidationError("language must be 'bn' or 'en'")
    user.language = lang
    user.language_set = True
    await session.commit()
    return user


async def mark_buy_guide_seen(session, user: User) -> User:
    """Guided buy (owner order 2 Dec 2026): the first-time "how to buy"
    guide shows only until the user taps Got it once."""
    user.buy_guide_seen = True
    await session.commit()
    return user


async def require_active(user: User) -> None:
    if user.is_suspended():
        raise SuspendedError("account suspended")


async def suspend_user(session, user_id: int, reason: str) -> User:
    from app.models import ActivityLog  # noqa: PLC0415

    user = await session.get(User, user_id)
    if user is None:
        raise ValidationError("user not found")
    user.status = "suspended"
    session.add(ActivityLog(user_id=user.id, action="user.suspend", details=reason))
    await session.commit()
    return user


async def reactivate_user(session, user_id: int) -> User:
    user = await session.get(User, user_id)
    if user is None:
        raise ValidationError("user not found")
    user.status = "active"
    await session.commit()
    return user


async def list_users(
    session, *, status: str | None = None, search: str | None = None,
    limit: int = 50, offset: int = 0,
) -> list[User]:
    stmt = select(User).order_by(User.id.desc()).limit(limit).offset(offset)
    if status:
        stmt = stmt.where(User.status == status)
    if search:
        like = f"%{search}%"
        stmt = stmt.where(
            or_(
                User.username.ilike(like),
                User.first_name.ilike(like),
                User.telegram_id == int(search) if search.isdigit() else False,
            )
        )
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def count_users(session, *, status: str | None = None) -> int:
    stmt = select(func.count(User.id))
    if status:
        stmt = stmt.where(User.status == status)
    result = await session.execute(stmt)
    return int(result.scalar_one())
