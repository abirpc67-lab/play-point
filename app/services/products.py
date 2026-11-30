"""PLAY POINT — catalogue service (categories, products, prices)."""
from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select

from app.models import Category, Product, ProductPrice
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
    min_qty="1", max_qty="1000",
) -> ProductPrice:
    product = await session.get(Product, product_id)
    if product is None:
        raise ValidationError("product not found")
    min_q, max_q = to_decimal(min_qty), to_decimal(max_qty)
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
    return price


async def toggle_product(session, product_id: int, active: bool) -> Product:
    product = await session.get(Product, product_id)
    if product is None:
        raise ValidationError("product not found")
    product.is_active = active
    await session.commit()
    return product
