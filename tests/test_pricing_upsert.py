"""Pricing upsert — setting a price from the dashboard must UPDATE the
product's existing price row, not insert a duplicate.

Bug found from the owner's 30 Nov voice-note video (he points at the
empty Buy Price column for USA Play Credit): set_price() always
inserted a new row, so setting only the buy price silently wiped the
sell rate (get_active_price reads the newest row) and piled up
duplicates. Now only the given fields change; the rest are kept.
"""
from __future__ import annotations

import pytest
from sqlalchemy import select

from app.models import ProductPrice
from app.security import ValidationError
from app.services import products as products_svc
from tests.conftest import make_buy_product, make_sell_product
from tests.test_payment_proofs import _FakeBot, _web_client_with_bot


async def _price_rows(session, product_id: int) -> list:
    result = await session.execute(
        select(ProductPrice).where(ProductPrice.product_id == product_id)
    )
    return list(result.scalars().all())


async def test_upsert_keeps_sell_rate_when_setting_buy_price(session):
    product = await make_sell_product(session, sell_rate="60.00")
    price = await products_svc.set_price(session, product.id, buy_price="55.00")
    assert price.buy_price is not None and str(price.buy_price) == "55.0000"
    assert price.sell_rate is not None and str(price.sell_rate) == "60.0000"
    rows = await _price_rows(session, product.id)
    assert len(rows) == 1  # no duplicate row


async def test_upsert_keeps_buy_price_when_setting_sell_rate(session):
    product = await make_buy_product(session, buy_price="10.00")
    price = await products_svc.set_price(session, product.id, sell_rate="60.00")
    assert str(price.buy_price) == "10.0000"
    assert str(price.sell_rate) == "60.0000"
    rows = await _price_rows(session, product.id)
    assert len(rows) == 1


async def test_upsert_keeps_min_max_when_blank(session):
    product = await make_buy_product(session, buy_price="10.00")
    await products_svc.set_price(session, product.id, min_qty="2", max_qty="50")
    price = await products_svc.set_price(session, product.id, buy_price="12.00")
    assert str(price.min_qty) == "2.0000"
    assert str(price.max_qty) == "50.0000"
    assert str(price.buy_price) == "12.0000"


async def test_insert_new_product_gets_defaults(session):
    product = await products_svc.create_product(session, "Fresh", "buy")
    price = await products_svc.set_price(session, product.id, buy_price="10.00")
    assert price.min_qty == 1
    assert price.max_qty == 1000
    assert price.sell_rate is None


async def test_upsert_rejects_bad_min_max(session):
    product = await make_buy_product(session, buy_price="10.00")
    with pytest.raises(ValidationError):
        await products_svc.set_price(session, product.id, min_qty="0")
    with pytest.raises(ValidationError):
        await products_svc.set_price(session, product.id, min_qty="10", max_qty="5")


async def test_web_pricing_add_omitted_min_max_keeps_current(tmp_path):
    """Regression (1 Dec): a submission that OMITS min/max fields entirely
    must keep the current values — the old Form("1000") default silently
    reset Max qty 10 -> 1000 on the six Play Points Account rows."""
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        async with factory() as s:
            product = await make_sell_product(s, sell_rate="60.00")
            await products_svc.set_price(s, product.id, min_qty="2", max_qty="10")
            await s.commit()
            pid = product.id
        # Only product_id + buy_price sent; min/max fields omitted entirely.
        resp = client.post("/pricing/add", data={
            "product_id": str(pid), "buy_price": "55",
        }, follow_redirects=False)
        assert resp.status_code == 303, resp.text
        async with factory() as s:
            rows = await _price_rows(s, pid)
            assert len(rows) == 1
            assert str(rows[0].buy_price) == "55.0000"
            assert str(rows[0].sell_rate) == "60.0000"
            assert str(rows[0].min_qty) == "2.0000"
            assert str(rows[0].max_qty) == "10.0000"
    finally:
        await eng.dispose()


async def test_web_pricing_add_updates_in_place(tmp_path):
    """Pricing form: buy price first, sell rate second — one row, both kept."""
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        async with factory() as s:
            product = await make_sell_product(s, sell_rate="60.00")
            await s.commit()
            pid = product.id
        resp = client.post("/pricing/add", data={
            "product_id": str(pid), "buy_price": "55", "sell_rate": "",
            "min_qty": "", "max_qty": "",
        }, follow_redirects=False)
        assert resp.status_code == 303, resp.text
        async with factory() as s:
            rows = await _price_rows(s, pid)
            assert len(rows) == 1
            assert str(rows[0].buy_price) == "55.0000"
            assert str(rows[0].sell_rate) == "60.0000"  # not wiped
        resp = client.get("/pricing")
        assert resp.status_code == 200
        assert "55.00" in resp.text
    finally:
        await eng.dispose()
