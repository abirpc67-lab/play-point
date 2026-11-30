"""Products/pricing, security helpers, DB constraints, admin/RBAC."""
from __future__ import annotations

import pytest
from sqlalchemy import select, text

from app.config import Settings
from app.models import Product, WalletLedger
from app.security import ValidationError, mask_secret, validate_reference
from app.services import admin as admin_svc
from app.services import products as products_svc
from app.services import wallet as wallet_svc
from app.utils import mask_account
from tests.conftest import make_user


async def test_price_null_means_not_set(session):
    product = await products_svc.create_product(session, "Pack X", "buy")
    price = await products_svc.get_active_price(session, product.id)
    assert price is None  # nothing configured yet — by design


async def test_set_price_and_toggle(session):
    product = await products_svc.create_product(session, "Pack Y", "buy")
    price = await products_svc.set_price(session, product.id, buy_price="12.50", min_qty="2", max_qty="50")
    assert price.buy_price == 12.5 or str(price.buy_price) == "12.5000"
    assert price.sell_rate is None
    await products_svc.toggle_product(session, product.id, False)
    refreshed = await session.get(Product, product.id)
    assert refreshed.is_active is False


async def test_invalid_product_kind(session):
    with pytest.raises(ValidationError):
        await products_svc.create_product(session, "Bad", "nonsense")


async def test_reference_validation():
    # bKash/Nagad transaction ID: 8-10 letters+digits, at least one
    # letter and one digit. bKash uses 10 chars, Nagad uses 8 (owner
    # order 30 Nov 22:12 — exactly-10 wrongly rejected real Nagad
    # TrxIDs like '76EDB575').
    assert validate_reference("AB12CD34EF") == "AB12CD34EF"
    assert validate_reference("9jx7k2m4p1") == "9jx7k2m4p1"
    assert validate_reference("76EDB575") == "76EDB575"  # 8 chars, Nagad
    assert validate_reference("72K8M9Q1") == "72K8M9Q1"  # 8 chars, Nagad
    with pytest.raises(ValidationError):
        validate_reference("ASDFJFJFF")  # 9 letters, no digits — the fake ref
    with pytest.raises(ValidationError):
        validate_reference("TXN-123_abc")  # old free-text format, now too long
    with pytest.raises(ValidationError):
        validate_reference("ABCDEFGHIJ")  # 10 letters, no digit
    with pytest.raises(ValidationError):
        validate_reference("1234567890")  # 10 digits, no letter
    with pytest.raises(ValidationError):
        validate_reference("76EDB57")  # 7 characters, too short
    with pytest.raises(ValidationError):
        validate_reference("AB12CD34EFG")  # 11 characters
    with pytest.raises(ValidationError):
        validate_reference("ESDGHUJIKLO")  # 11 letters, no digit
    with pytest.raises(ValidationError):
        validate_reference("bad ref!")  # space + punctuation


async def test_mask_account():
    assert mask_account("01712345678") == "********678"
    assert mask_account("") == "—"
    assert mask_account(None) == "—"


async def test_token_never_in_repr():
    s = Settings(bot_token="123456:ABC-DEF1234ghIkl-zyx57W2v1u123ew11", admin_ids={1})
    assert "123456" not in repr(s)
    assert "ABC" not in repr(s)
    assert "***SET***" in repr(s)
    assert mask_secret("123456:ABC-DEF") == "1234...DEF"


async def test_non_admin_has_no_permissions(session):
    user = await make_user(session, 401)
    assert await admin_svc.is_admin(session, user.telegram_id) is False
    assert await admin_svc.has_permission(session, user.telegram_id, "orders.approve") is False


async def test_roles_created_and_bootstrap(session):
    await admin_svc.ensure_roles_exist(session)
    admin = await admin_svc.bootstrap_super_admin(session, 999001)
    assert admin is not None
    assert await admin_svc.is_admin(session, 999001) is True
    assert await admin_svc.has_permission(session, 999001, "roles.manage") is True
    assert await admin_svc.has_permission(session, 999001, "finance.refund") is True
    roles = await admin_svc.get_admin_role_names(session, 999001)
    assert "super_admin" in roles


async def test_grant_role_and_permission_matrix(session):
    await admin_svc.ensure_roles_exist(session)
    user = await make_user(session, 402)
    await admin_svc.grant_role(session, user.telegram_id, "order_manager")
    assert await admin_svc.has_permission(session, user.telegram_id, "orders.approve") is True
    assert await admin_svc.has_permission(session, user.telegram_id, "finance.approve") is False
    assert await admin_svc.has_permission(session, user.telegram_id, "roles.manage") is False
    with pytest.raises(ValidationError):
        await admin_svc.grant_role(session, user.telegram_id, "wizard")


async def test_ledger_immutable_trigger(session, engine):
    user = await make_user(session, 403)
    await wallet_svc.manual_adjust(session, 999, user.id, "10.00", reason="seed")
    entry = (await session.execute(select(WalletLedger))).scalars().first()
    assert entry is not None
    # UPDATE must fail (trigger). Use a raw connection on the same engine.
    from sqlalchemy.ext.asyncio import async_sessionmaker  # noqa: PLC0415
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as s2:
        with pytest.raises(Exception):
            await s2.execute(
                text("UPDATE wallet_ledger SET amount = 999 WHERE id = :id"),
                {"id": entry.id},
            )
            await s2.commit()
        await s2.rollback()
        with pytest.raises(Exception):
            await s2.execute(
                text("DELETE FROM wallet_ledger WHERE id = :id"),
                {"id": entry.id},
            )
            await s2.commit()
        await s2.rollback()
    # Row still intact.
    again = await session.get(WalletLedger, entry.id)
    assert again is not None and str(again.amount) == "10.0000"


async def test_duplicate_telegram_id_rejected(engine):
    # get_or_create_user is idempotent by design, so the unique constraint
    # is exercised with a raw second insert of the same telegram_id.
    from sqlalchemy import text  # noqa: PLC0415
    from sqlalchemy.ext.asyncio import async_sessionmaker  # noqa: PLC0415
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as s:
        await make_user(s, 404)
    async with factory() as s:
        with pytest.raises(Exception):
            await s.execute(
                text("INSERT INTO users (telegram_id, status, language) "
                     "VALUES (404, 'active', 'en')")
            )
            await s.commit()
        await s.rollback()


async def test_maintenance_toggle(session):
    assert await admin_svc.maintenance_enabled(session) is False
    await admin_svc.set_setting(session, "maintenance_mode", "true")
    assert await admin_svc.maintenance_enabled(session) is True
    await admin_svc.set_setting(session, "maintenance_mode", "false")
    assert await admin_svc.maintenance_enabled(session) is False
