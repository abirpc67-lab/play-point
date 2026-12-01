"""Products page ✏️ Edit button (owner order 1 Dec 2026): every row
links to the Pricing page for that product, which preselects it in
the price form and highlights its row. No second edit form — the
existing pricing_add flow is reused.
"""
from __future__ import annotations

from app.services import products as products_svc
from tests.test_payment_proofs import _FakeBot, _web_client_with_bot


async def _seed_product(factory):
    async with factory() as s:
        product = await products_svc.create_product(s, "🇺🇸 USA Play Credit", "play_credit")
        await products_svc.set_price(
            s, product.id, buy_price="10.00", sell_rate="60.00",
        )
        return product.id


async def test_products_page_has_edit_link_per_product(tmp_path):
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        pid = await _seed_product(factory)
        resp = client.get("/products")
        assert resp.status_code == 200, resp.text
        assert "✏️ Edit" in resp.text
        assert f'href="/pricing?product={pid}"' in resp.text
    finally:
        await eng.dispose()


async def test_pricing_page_preselects_product_from_query(tmp_path):
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        pid = await _seed_product(factory)
        resp = client.get(f"/pricing?product={pid}")
        assert resp.status_code == 200, resp.text
        # The price form's Product ID field is prefilled…
        assert f'value="{pid}"' in resp.text
        # …and the product's own row is highlighted.
        assert "row-highlight" in resp.text
        assert 'id="highlight-row"' in resp.text
    finally:
        await eng.dispose()


async def test_pricing_page_without_param_has_no_preselect(tmp_path):
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        await _seed_product(factory)
        resp = client.get("/pricing")
        assert resp.status_code == 200, resp.text
        assert "row-highlight" not in resp.text
    finally:
        await eng.dispose()
