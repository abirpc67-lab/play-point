"""Seed Telegram Stars sell packages (owner order 30 Nov 19:46).

Star Sell: 150/250/350/500/750/1000 stars at 1.1 BDT per star.
sell_rate is the TOTAL package price (like point_sell packages):
150->165, 250->275, 350->385, 500->550, 750->825, 1000->1100 BDT.
min_qty == max_qty == package size, so tapping a package goes
straight to the confirm estimate (no quantity prompt).

Usage: .venv/bin/python scripts/seed_star_sell.py
Idempotent: skips products that already exist.
"""
import asyncio
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

from app.database import get_session_factory  # noqa: E402
from app.models import Category  # noqa: E402
from app.services import products as products_svc  # noqa: E402

PACKAGES = [
    (150, "165.00"),
    (250, "275.00"),
    (350, "385.00"),
    (500, "550.00"),
    (750, "825.00"),
    (1000, "1100.00"),
]
RATE_PER_STAR = Decimal("1.1")
# ✏️ Custom Amount (owner order 30 Nov 19:51): any amount 1-100000,
# no rate — the request goes to the admin like Point Sell custom.
CUSTOM_AMOUNT = ("✏️ Custom Amount", "1", "100000")


async def main() -> None:
    factory = get_session_factory()
    async with factory() as session:
        result = await session.execute(
            select(Category).where(Category.name == "⭐ Star Sell")
        )
        category = result.scalar_one_or_none()
        if category is None:
            category = Category(name="⭐ Star Sell", kind="sell", sort_order=5)
            session.add(category)
            await session.commit()
            print(f"category created: id={category.id} ⭐ Star Sell")
        else:
            print(f"category exists: id={category.id} ⭐ Star Sell")
        for size, total in PACKAGES:
            assert Decimal(total) == Decimal(size) * RATE_PER_STAR, (size, total)
            existing = await session.execute(
                select(products_svc.Product).where(
                    products_svc.Product.name == f"{size} Stars",
                    products_svc.Product.kind == "star",
                )
            )
            if existing.scalar_one_or_none() is not None:
                print(f"  exists: {size} Stars")
                continue
            product = await products_svc.create_product(
                session, f"{size} Stars", "star",
                category_id=category.id,
                description=f"Sell {size} Telegram Stars in one package.",
            )
            await products_svc.set_price(
                session, product.id, sell_rate=total,
                min_qty=str(size), max_qty=str(size),
            )
            print(f"  created: {size} Stars (id={product.id}) = {total} BDT")
        name, min_q, max_q = CUSTOM_AMOUNT
        existing = await session.execute(
            select(products_svc.Product).where(
                products_svc.Product.name == name,
                products_svc.Product.kind == "star",
            )
        )
        if existing.scalar_one_or_none() is not None:
            print(f"  exists: {name}")
        else:
            product = await products_svc.create_product(
                session, name, "star",
                category_id=category.id,
                description="Sell any custom amount of Telegram Stars.",
            )
            await products_svc.set_price(
                session, product.id, sell_rate=None,
                min_qty=min_q, max_qty=max_q,
            )
            print(f"  created: {name} (id={product.id}) = {min_q}-{max_q}, no rate")


if __name__ == "__main__":
    asyncio.run(main())
