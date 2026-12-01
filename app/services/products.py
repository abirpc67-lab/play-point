"""PLAY POINT — catalogue service (categories, products, prices)."""
from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select

from app.models import Category, PriceChangeLog, Product, ProductPrice
from app.security import ValidationError
from app.utils import to_decimal


async def list_categories(session, kind: str | None = None) -> list[Category]:
    stmt = select(Category).where(Category.is_active.is_(True)).order_by(Category.sort_order, Category.id)
    if kind:
        stmt = stmt.where(Category.kind == kind)
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def list_products(
    session, kind: str | None = None, active_only: bool = True
) -> list[Product]:
    stmt = select(Product).order_by(Product.id)
    if kind:
        stmt = stmt.where(Product.kind == kind)
    if active_only:
        stmt = stmt.where(Product.is_active.is_(True))
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def get_active_price(session, product_id: int) -> ProductPrice | None:
    result = await session.execute(
        select(ProductPrice)
        .where(ProductPrice.product_id == product_id)
        .where(ProductPrice.is_active.is_(True))
        .order_by(ProductPrice.id.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def create_product(
    session, name: str, kind: str, category_id: int | None = None,
    description: str | None = None,
) -> Product:
    name = (name or "").strip()
    if not name:
        raise ValidationError("product name is required")
    if kind not in ("buy", "play_credit", "gpc", "coupon", "playpass_offer", "point_sell", "star"):
        raise ValidationError("kind must be buy, play_credit, gpc, coupon, playpass_offer, point_sell or star")
    product = Product(name=name, kind=kind, category_id=category_id, description=description)
    session.add(product)
    await session.commit()
    return product


async def set_price(
    session, product_id: int, *, buy_price=None, sell_rate=None,
    min_qty=None, max_qty=None, changed_by: int | None = None,
) -> ProductPrice:
    """Create or update the product's price (UPSERT).

    When the product already has an active price row, only the fields
    given (not None) are updated — the others are kept. Previously this
    always inserted a new row, so setting only the buy price from the
    Pricing page silently wiped the sell rate (the newest row wins in
    get_active_price) and piled up duplicate rows. A blank min/max
    keeps the current values; a new product gets 1 / 1000.

    Smart batch 4 #38: every buy/sell change is also written to the
    price_change_log, so the old price is never lost.
    """
    product = await session.get(Product, product_id)
    if product is None:
        raise ValidationError("product not found")
    existing = await get_active_price(session, product_id)
    if existing is not None:
        min_q = to_decimal(min_qty) if min_qty is not None else existing.min_qty
        max_q = to_decimal(max_qty) if max_qty is not None else existing.max_qty
        if min_q <= 0 or max_q < min_q:
            raise ValidationError("invalid min/max quantity")
        old_buy, old_sell = existing.buy_price, existing.sell_rate
        existing.min_qty = min_q
        existing.max_qty = max_q
        if buy_price is not None:
            existing.buy_price = to_decimal(buy_price)
        if sell_rate is not None:
            existing.sell_rate = to_decimal(sell_rate)
        if existing.buy_price != old_buy or existing.sell_rate != old_sell:
            session.add(PriceChangeLog(
                product_id=product.id, changed_by=changed_by,
                old_buy_price=old_buy, new_buy_price=existing.buy_price,
                old_sell_rate=old_sell, new_sell_rate=existing.sell_rate,
            ))
        await session.commit()
        return existing
    min_q = to_decimal(min_qty) if min_qty is not None else Decimal("1")
    max_q = to_decimal(max_qty) if max_qty is not None else Decimal("1000")
    if min_q <= 0 or max_q < min_q:
        raise ValidationError("invalid min/max quantity")
    price = ProductPrice(
        product_id=product.id,
        min_qty=min_q,
        max_qty=max_q,
        buy_price=to_decimal(buy_price) if buy_price is not None else None,
        sell_rate=to_decimal(sell_rate) if sell_rate is not None else None,
    )
    session.add(price)
    await session.commit()
    if price.buy_price is not None or price.sell_rate is not None:
        session.add(PriceChangeLog(
            product_id=product.id, changed_by=changed_by,
            old_buy_price=None, new_buy_price=price.buy_price,
            old_sell_rate=None, new_sell_rate=price.sell_rate,
        ))
        await session.commit()
    return price


async def toggle_product(session, product_id: int, active: bool) -> Product:
    product = await session.get(Product, product_id)
    if product is None:
        raise ValidationError("product not found")
    product.is_active = active
    await session.commit()
    return product
