"""User registration, language, suspension, referrals."""
from __future__ import annotations

import pytest
from sqlalchemy import select

from app.models import Referral, User, Wallet
from app.security import SuspendedError, ValidationError
from app.services import users as users_svc
from tests.conftest import make_user


async def test_register_creates_user_and_wallet(session):
    user, created = await users_svc.get_or_create_user(session, 111, "alice", "Alice")
    assert created is True
    assert user.telegram_id == 111
    assert user.status == "active"
    assert user.language == "en"
    wallet = (await session.execute(
        select(Wallet).where(Wallet.user_id == user.id)
    )).scalar_one_or_none()
    assert wallet is not None
    assert wallet.available_balance == 0


async def test_register_twice_returns_same_user(session):
    u1, c1 = await users_svc.get_or_create_user(session, 112, "bob", "Bob")
    u2, c2 = await users_svc.get_or_create_user(session, 112, "bob", "Bob")
    assert c1 is True and c2 is False
    assert u1.id == u2.id
    count = (await session.execute(select(User))).scalars().all()
    assert len([u for u in count if u.telegram_id == 112]) == 1


async def test_set_language(session):
    user = await make_user(session, 113)
    await users_svc.set_language(session, user, "bn")
    assert user.language == "bn"
    with pytest.raises(ValidationError):
        await users_svc.set_language(session, user, "fr")


async def test_suspend_blocks_actions(session):
    user = await make_user(session, 114)
    await users_svc.suspend_user(session, user.id, reason="test")
    assert user.status == "suspended"
    with pytest.raises(SuspendedError):
        await users_svc.require_active(user)
    await users_svc.reactivate_user(session, user.id)
    assert user.status == "active"
    await users_svc.require_active(user)


async def test_referral_links_users(session):
    referrer = await make_user(session, 115, "ref")
    user, _ = await users_svc.get_or_create_user(
        session, 116, "new", "New", referrer_telegram_id=115
    )
    assert user.referrer_id == referrer.id
    row = (await session.execute(
        select(Referral).where(Referral.referred_id == user.id)
    )).scalar_one_or_none()
    assert row is not None and row.referrer_id == referrer.id


async def test_referral_self_is_ignored(session):
    user, _ = await users_svc.get_or_create_user(
        session, 117, "self", "Self", referrer_telegram_id=117
    )
    assert user.referrer_id is None


async def test_list_and_count_users(session):
    await make_user(session, 118, "u1")
    await make_user(session, 119, "u2")
    users = await users_svc.list_users(session)
    assert len(users) == 2
    assert await users_svc.count_users(session) == 2
    assert await users_svc.count_users(session, status="suspended") == 0
