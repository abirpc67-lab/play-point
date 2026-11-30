"""Seed Play Points Accounts for Buy (owner order 30 Nov 20:12).

Buy -> Play Points Accounts: the same country list as Play Credits sell
(USA, UK, Japan, Hong Kong, Saudi Arabia, Switzerland), flat price
20 BDT per account. Quantity 1-10 accounts per order.

Usage: .venv/bin/python scripts/seed_buy_accounts.py
Idempotent: skips products that already exist.
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

from app.database import get_session_factory  # noqa: E402
from app.models import Category  # noqa: E402
from app.services import products as products_svc  # noqa: E402

# Same countries as the active Play Credit sell list.
COUNTRIES = [
    "🇺🇸 USA",
    "🇬🇧 UK",
    "🇯🇵 Japan",
    "🇭🇰 Hong Kong",
    "🇸🇦 Saudi Arabia",
    "🇨🇭 Switzerland",
]
PRICE_BDT = "20.00"
MIN_QTY, MAX_QTY = "1", "10"


async def main() -> None:
    factory = get_session_factory()
    async with factory() as session:
        result = await session.execute(
            select(Category).where(Category.name == "👤 Play Points Accounts")
        )
        category = result.scalar_one_or_none()
        if category is None:
            raise SystemExit("category '👤 Play Points Accounts' not found")
        print(f"category: id={category.id} {category.name}")
        for country in COUNTRIES:
            name = f"{country} Play Points Account"
            existing = await session.execute(
                select(products_svc.Product).where(
                    products_svc.Product.name == name,
                    products_svc.Product.kind == "buy",
                )
            )
            if existing.scalar_one_or_none() is not None:
                print(f"  exists: {name}")
                continue
            product = await products_svc.create_product(
                session, name, "buy",
                category_id=category.id,
                description="Play Points account. Your own email is required.",
            )
            await products_svc.set_price(
                session, product.id, buy_price=PRICE_BDT,
                min_qty=MIN_QTY, max_qty=MAX_QTY,
            )
            print(f"  created: {name} (id={product.id}) = {PRICE_BDT} BDT")


if __name__ == "__main__":
    asyncio.run(main())
