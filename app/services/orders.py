"""PLAY POINT — order service.

All status changes go through :func:`set_order_status` — the single place
that writes ``order_status_history``. Cancellation is one request per order
(enforced by a UNIQUE constraint and a pre-check).
"""
from __future__ import annotations

from decimal import Decimal

from sqlalchemy import or_, select

from app.models import (
    ORDER_STATUSES,
    CancellationRequest,
    Order,
    OrderItem,
    OrderStatusHistory,
    Product,
    ProductPrice,
    Transaction,
    User,
)
from app.security import AlreadyProcessedError, ValidationError
from app.services import wallet as wallet_svc
from app.services.users import InsufficientFundsError, require_active
from app.utils import generate_order_number, generate_transaction_id, to_decimal

SELL_CATEGORIES = ("play_credit", "gpc", "coupon", "playpass_offer", "point_sell", "star")


class DuplicateOrderError(AlreadyProcessedError):
    pass


async def _active_price(session, product_id: int) -> ProductPrice | None:
    result = await session.execute(
        select(ProductPrice)
        .where(ProductPrice.product_id == product_id)
        .where(ProductPrice.is_active.is_(True))
        .order_by(ProductPrice.id.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def _check_quantity(price: ProductPrice, quantity: Decimal) -> None:
    if quantity < price.min_qty or quantity > price.max_qty:
        raise ValidationError(
            f"quantity must be between {price.min_qty} and {price.max_qty}"
        )


async def _duplicate_pending(
    session, user_id: int, kind: str, category: str | None, quantity: Decimal,
    product_id: int | None = None,
) -> bool:
    """A pending/under-review order for the SAME product and quantity
    (audit fix, 4 Dec 2026): the old check ignored product_id, so a
    pending buy of qty 2 (USA accounts) blocked a buy of qty 2 for
    ANY other product, and a pending USA 10-unit sell blocked a UK
    10-unit sell. Different products are different orders."""
    stmt = select(Order).where(
        Order.user_id == user_id,
        Order.kind == kind,
        Order.status.in_(["pending", "under_review"]),
        Order.quantity == quantity,
    )
    if category:
        stmt = stmt.where(Order.category == category)
    if product_id is not None:
        stmt = stmt.where(Order.product_id == product_id)
    result = await session.execute(stmt)
    return result.scalar_one_or_none() is not None


async def create_buy_order(
    session, user: User, product_id: int, quantity, payment_method_id: int,
    payment_reference: str, coupon_code: str | None = None,
    payment_proof_path: str | None = None,
    fee: Decimal = Decimal("0"),
    buyer_email: str | None = None,
    buyer_password: str | None = None,
) -> Order:
    await require_active(user)
    quantity = to_decimal(quantity)
    product = await session.get(Product, product_id)
    if product is None or not product.is_active:
        raise ValidationError("product not found or inactive")
    price = await _active_price(session, product_id)
    if price is None or price.buy_price is None:
        raise ValidationError("price not configured yet — ask the admin")
    await _check_quantity(price, quantity)
    if await _duplicate_pending(session, user.id, "buy", None, quantity, product.id):
        raise DuplicateOrderError("you already have a pending buy order like this")

    total = (quantity * price.buy_price).quantize(Decimal("0.0001"))
    # Transaction fee (smart batch 2 #26): added to what the buyer pays,
    # 0 by default so existing behaviour is unchanged.
    fee = to_decimal(fee or 0)
    if fee > 0:
        total = (total + fee).quantize(Decimal("0.0001"))
    order = Order(
        order_number=generate_order_number(),
        user_id=user.id,
        kind="buy",
        product_id=product.id,
        quantity=quantity,
        unit_price=price.buy_price,
        total_amount=total,
        status="pending",
        payment_method_id=payment_method_id,
        payment_reference=payment_reference,
        payment_proof_path=payment_proof_path,
        coupon_code=coupon_code,
        buyer_email=buyer_email,
        buyer_password=buyer_password,
    )
    session.add(order)
    await session.flush()
    session.add(OrderItem(
        order_id=order.id, product_id=product.id,
        quantity=quantity, unit_price=price.buy_price, total=total,
    ))
    session.add(OrderStatusHistory(
        order_id=order.id, old_status=None, new_status="pending",
        changed_by=user.telegram_id, note="Order created",
    ))
    session.add(Transaction(
        transaction_id=generate_transaction_id(),
        user_id=user.id, kind="buy", amount=total,
        status="pending", order_id=order.id,
    ))
    await session.commit()
    return order


async def _create_sell(
    session, user: User, category: str, quantity, kind: str,
    product_id: int | None = None,
    fee: Decimal = Decimal("0"),
    payment_reference: str | None = None,
    payment_proof_path: str | None = None,
) -> Order:
    await require_active(user)
    if category not in SELL_CATEGORIES:
        raise ValidationError("category must be play_credit or gpc")
    quantity = to_decimal(quantity)
    # Rate comes from the configured sell product for this category.
    # When a specific country product was picked, use it; otherwise
    # fall back to the first active product of the category.
    if product_id is not None:
        product = await session.get(Product, product_id)
        if product is None or not product.is_active or product.kind != category:
            raise ValidationError("sell product not found")
    else:
        result = await session.execute(
            select(Product)
            .where(Product.kind == category, Product.is_active.is_(True))
            .order_by(Product.id)
            .limit(1)
        )
        product = result.scalar_one_or_none()
    if product is None:
        raise ValidationError("sell rate not configured yet — ask the admin")
    price = await _active_price(session, product.id)
    if price is None or price.sell_rate is None:
        raise ValidationError("sell rate not configured yet — ask the admin")
    await _check_quantity(price, quantity)
    if await _duplicate_pending(session, user.id, kind, category, quantity, product.id):
        raise DuplicateOrderError("you already have a pending sell order like this")

    # Point Sell packages, Star packages, Coupons and PlayPass offers:
    # sell_rate is the TOTAL package price (e.g. 600 Points = 850 BDT;
    # 150 Stars = 165 BDT; $1 Coupon = 45 BDT; Roblox 80% $5 Offer = 60
    # BDT), not a per-unit rate.
    if product.kind in ("point_sell", "star", "coupon", "playpass_offer"):
        payout = price.sell_rate.quantize(Decimal("0.0001"))
    else:
        payout = (quantity * price.sell_rate).quantize(Decimal("0.0001"))
    # Transaction fee (smart batch 2 #26): deducted from the payout,
    # never below zero; 0 by default.
    fee = to_decimal(fee or 0)
    if fee > 0:
        payout = max(Decimal("0"), (payout - fee).quantize(Decimal("0.0001")))
    order = Order(
        order_number=generate_order_number(),
        user_id=user.id,
        kind=kind,
        category=category,
        product_id=product.id,
        quantity=quantity,
        unit_price=price.sell_rate,
        total_amount=payout,
        payout_amount=payout,
        status="pending",
        payment_reference=payment_reference,
        payment_proof_path=payment_proof_path,
    )
    session.add(order)
    await session.flush()
    session.add(OrderItem(
        order_id=order.id, product_id=product.id,
        quantity=quantity, unit_price=price.sell_rate, total=payout,
    ))
    session.add(OrderStatusHistory(
        order_id=order.id, old_status=None, new_status="pending",
        changed_by=user.telegram_id, note="Sell order created",
    ))
    session.add(Transaction(
        transaction_id=generate_transaction_id(),
        user_id=user.id, kind=kind, amount=payout,
        status="pending", order_id=order.id,
    ))
    # Payout waits in pending until an admin approves the sell.
    await wallet_svc.add_pending_sell(session, user.id, payout, order.id)
    # add_pending_sell commits; re-load the order in the new transaction.
    await session.refresh(order)
    return order


async def create_sell_order(
    session, user: User, category: str, quantity, product_id: int | None = None,
    fee: Decimal = Decimal("0"),
    payment_reference: str | None = None,
    payment_proof_path: str | None = None,
) -> Order:
    return await _create_sell(session, user, category, quantity, "sell", product_id, fee=fee,
                              payment_reference=payment_reference,
                              payment_proof_path=payment_proof_path)


async def create_quick_sell(
    session, user: User, category: str, quantity, product_id: int | None = None,
    fee: Decimal = Decimal("0"),
    payment_reference: str | None = None,
    payment_proof_path: str | None = None,
) -> Order:
    return await _create_sell(session, user, category, quantity, "quick_sell", product_id, fee=fee,
                              payment_reference=payment_reference,
                              payment_proof_path=payment_proof_path)


async def set_order_status(
    session, order_id: int, new_status: str, changed_by: int, note: str = ""
) -> Order:
    if new_status not in ORDER_STATUSES:
        raise ValidationError(f"unknown status: {new_status}")
    order = await session.get(Order, order_id)
    if order is None:
        raise ValidationError("order not found")
    old_status = order.status
    if old_status == new_status:
        return order
    terminal = {"completed", "rejected", "cancelled"}
    if old_status in terminal:
        raise AlreadyProcessedError(f"order is already {old_status}")

    order.status = new_status
    session.add(OrderStatusHistory(
        order_id=order.id, old_status=old_status, new_status=new_status,
        changed_by=changed_by, note=note,
    ))

    # Money side-effects, exactly once per transition — committed together
    # with the status change below (single atomic commit).
    if order.kind in ("sell", "quick_sell"):
        if new_status == "approved":
            await wallet_svc.move_pending_to_available(
                session, order.user_id, order.payout_amount or Decimal("0"),
                order.id, commit=False,
            )
            await _set_transaction_status(session, order.id, "completed")
        elif new_status in ("rejected", "cancelled"):
            await wallet_svc.release_pending_sell(
                session, order.user_id, order.payout_amount or Decimal("0"),
                order.id, commit=False,
            )
            await _set_transaction_status(session, order.id, "rejected")
    elif order.kind == "buy":
        if new_status == "completed":
            await _set_transaction_status(session, order.id, "completed")
        elif new_status in ("rejected", "cancelled"):
            await _set_transaction_status(session, order.id, "rejected")

    await session.commit()
    return order


async def _set_transaction_status(session, order_id: int, status: str) -> None:
    result = await session.execute(
        select(Transaction).where(Transaction.order_id == order_id)
    )
    txn = result.scalar_one_or_none()
    if txn is not None and txn.status == "pending":
        txn.status = status


async def request_cancellation(
    session, user: User, order_id: int, reason: str
) -> CancellationRequest:
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError("a reason is required to cancel an order")
    order = await session.get(Order, order_id)
    if order is None or order.user_id != user.id:
        raise ValidationError("order not found")
    # Duplicate check first: a second request for the same order is a
    # duplicate, even though the order is now in "cancellation_requested".
    existing = await session.execute(
        select(CancellationRequest).where(CancellationRequest.order_id == order.id)
    )
    if existing.scalar_one_or_none() is not None:
        raise DuplicateOrderError("a cancellation request already exists for this order")
    if order.status not in ("pending", "under_review"):
        raise ValidationError(
            f"only Pending / Under Review orders can be cancelled "
            f"(current: {order.status})"
        )
    req = CancellationRequest(order_id=order.id, user_id=user.id, reason=reason)
    session.add(req)
    order.status = "cancellation_requested"
    session.add(OrderStatusHistory(
        order_id=order.id, old_status="pending",
        new_status="cancellation_requested",
        changed_by=user.telegram_id, note=f"Cancellation requested: {reason}",
    ))
    await session.commit()
    return req


async def review_cancellation(
    session, cancellation_id: int, admin_telegram_id: int, approve: bool
) -> CancellationRequest:
    req = await session.get(CancellationRequest, cancellation_id)
    if req is None:
        raise ValidationError("cancellation request not found")
    if req.status != "pending":
        raise AlreadyProcessedError(f"cancellation already {req.status}")
    order = await session.get(Order, req.order_id)
    req.status = "approved" if approve else "rejected"
    req.reviewed_by = admin_telegram_id
    if approve:
        # set_order_status handles the pending-release for sell orders.
        await set_order_status(
            session, order.id, "cancelled", admin_telegram_id,
            note="Cancellation approved",
        )
        # set_order_status committed; refresh req state.
        await session.refresh(req)
    else:
        order.status = "pending"
        session.add(OrderStatusHistory(
            order_id=order.id, old_status="cancellation_requested",
            new_status="pending", changed_by=admin_telegram_id,
            note="Cancellation rejected",
        ))
        await session.commit()
    return req


async def list_user_orders(
    session, user_id: int, limit: int = 10, offset: int = 0
) -> list[Order]:
    result = await session.execute(
        select(Order)
        .where(Order.user_id == user_id)
        .order_by(Order.id.desc())
        .limit(limit).offset(offset)
    )
    return list(result.scalars().all())


async def search_orders(
    session, *, query: str | None = None, status: str | None = None,
    kind: str | None = None, limit: int = 50, offset: int = 0,
) -> list[Order]:
    stmt = select(Order).order_by(Order.id.desc()).limit(limit).offset(offset)
    if status:
        stmt = stmt.where(Order.status == status)
    if kind:
        stmt = stmt.where(Order.kind == kind)
    if query:
        like = f"%{query}%"
        stmt = stmt.where(
            or_(Order.order_number.ilike(like), Order.payment_reference.ilike(like))
        )
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def get_order(session, order_id: int) -> Order | None:
    return await session.get(Order, order_id)
