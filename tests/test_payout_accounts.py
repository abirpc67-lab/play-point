"""Saved payout numbers — one-time wallet setup (owner order 1 Dec 2026)."""
from __future__ import annotations

import pytest

from app.security import ValidationError
from app.services import payout_accounts as payout_svc
from tests.conftest import make_method, make_user


async def test_set_get_and_replace_payout_account(session):
    user = await make_user(session, 301)
    bkash = await make_method(session, "bKash", "01712345678")
    nagad = await make_method(session, "Nagad", "01812345678")

    assert await payout_svc.get_account(session, user.id, bkash.id) is None
    row = await payout_svc.set_account(session, user.id, bkash.id, "01711111111")
    assert row.account_number == "01711111111"
    assert (await payout_svc.get_account(session, user.id, bkash.id)).account_number == "01711111111"

    # Replacing keeps one row per (user, method).
    row2 = await payout_svc.set_account(session, user.id, bkash.id, "01722222222")
    assert row2.id == row.id
    assert row2.account_number == "01722222222"
    assert len(await payout_svc.list_accounts(session, user.id)) == 1

    # A second method is a separate row.
    await payout_svc.set_account(session, user.id, nagad.id, "01899999999")
    assert len(await payout_svc.list_accounts(session, user.id)) == 2


async def test_set_payout_account_rejects_bad_number(session):
    user = await make_user(session, 302)
    method = await make_method(session)
    with pytest.raises(ValidationError):
        await payout_svc.set_account(session, user.id, method.id, "123")
