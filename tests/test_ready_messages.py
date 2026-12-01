"""Ready Messages (owner order 1 Dec 2026): many ready-made texts on
the dashboard — login steps, wrong password, code asks — the admin
copies or sends in one tap, in the user's language.
"""
from __future__ import annotations

import pytest

from app.services import ready_messages as ready_svc


async def test_seed_inserts_ten_and_is_idempotent(session_factory):
    async with session_factory() as s:
        added = await ready_svc.ensure_seed(s)
        assert added == len(ready_svc.SEED_MESSAGES) == 10
        again = await ready_svc.ensure_seed(s)
        assert again == 0
        rows = await ready_svc.list_active(s)
        assert len(rows) == 10
        cats = {r.category for r in rows}
        assert "🎁 Free Items" in cats and "💬 General" in cats
        by_key = {r.key: r for r in rows}
        assert "fa_password_wrong" in by_key
        assert "incorrect" in by_key["fa_password_wrong"].text_en
        assert "Forgot password" in by_key["fa_password_wrong"].text_en


async def test_text_for_language(session_factory):
    async with session_factory() as s:
        await ready_svc.ensure_seed(s)
        rows = await ready_svc.list_active(s)
        row = next(r for r in rows if r.key == "fa_password_wrong")
        assert "ভুল" in ready_svc.text_for("bn", row)
        assert "incorrect" in ready_svc.text_for("en", row)
        assert "incorrect" in ready_svc.text_for(None, row)


async def test_crud_and_toggle(session_factory):
    async with session_factory() as s:
        row = await ready_svc.create_message(
            s, key="test_one", category="💬 General", title="Test",
            text_en="Hello", text_bn="হ্যালো",
        )
        row_id = row.id
        assert row_id is not None
        assert row.text_bn == "হ্যালো"
        with pytest.raises(ValueError, match="already exists"):
            await ready_svc.create_message(
                s, key="test_one", category="💬 General", title="Dup",
                text_en="x", text_bn="y",
            )
        updated = await ready_svc.update_message(s, row_id, title="Test 2")
        assert updated.title == "Test 2"
        off = await ready_svc.set_active(s, row_id, False)
        assert off.is_active is False
        assert all(r.id != row_id for r in await ready_svc.list_active(s))
        assert await ready_svc.delete_message(s, row_id) is True
        assert await ready_svc.delete_message(s, row_id) is False
        assert await ready_svc.get_message(s, row_id) is None
