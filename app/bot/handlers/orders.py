"""PLAY POINT — My Orders + order detail + cancellation requests."""
from __future__ import annotations

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from sqlalchemy import select

from app.bot.display import category_label, kind_label, status_label
from app.bot.handlers.common import answer_or_edit
from app.bot.keyboards import back_home_keyboard, home_keyboard, order_detail_keyboard, orders_keyboard
from app.i18n import t
from app.models import Order
from app.security import ValidationError
from app.services import orders as orders_svc
from app.utils import money_str

router = Router()


class CancelStates(StatesGroup):
    reason = State()


def order_text(order: Order, lang: str) -> str:
    lines = [
        f"🆔 {order.order_number}",
        f"📌 Status: {status_label(order.status, lang)}",
        f"📦 Kind: {kind_label(order.kind, lang)}"
        + (f" ({category_label(order.category, lang)})" if order.category else ""),
        f"🔢 Quantity: {order.quantity}",
    ]
    # Sell orders: total == payout, so show only the payout line.
    if order.kind in ("sell", "quick_sell"):
        lines.append(f"💵 Payout: {money_str(order.payout_amount)} BDT")
    else:
        lines.append(f"💰 Total: {money_str(order.total_amount)} BDT")
    if order.payment_reference:
        lines.append(f"🧾 Reference: {order.payment_reference}")
    lines.append(f"📅 {order.created_at.strftime('%Y-%m-%d %H:%M')}")
    return "\n".join(lines)


@router.callback_query(F.data == "menu:orders")
async def cb_my_orders(callback: CallbackQuery, db_user, lang: str, session_factory):
    async with session_factory() as session:
        orders = await orders_svc.list_user_orders(session, db_user.id, limit=10)
    if not orders:
        await answer_or_edit(callback, t("no_orders", lang), back_home_keyboard(lang))
        return
    await answer_or_edit(
        callback,
        "📋 " + ("My Orders" if lang == "en" else "আমার অর্ডার"),
        orders_keyboard(lang, orders),
    )


@router.callback_query(F.data.startswith("ord:view:"))
async def cb_order_view(callback: CallbackQuery, db_user, lang: str, session_factory):
    order_id = int(callback.data.split(":")[2])
    async with session_factory() as session:
        order = await orders_svc.get_order(session, order_id)
    if order is None or order.user_id != db_user.id:
        await callback.answer(t("not_found", lang), show_alert=True)
        return
    await answer_or_edit(callback, order_text(order, lang), order_detail_keyboard(lang, order))


@router.callback_query(F.data.startswith("ord:cancel:"))
async def cb_order_cancel_start(
    callback: CallbackQuery, db_user, lang: str, session_factory, state: FSMContext,
):
    order_id = int(callback.data.split(":")[2])
    async with session_factory() as session:
        order = await orders_svc.get_order(session, order_id)
    if order is None or order.user_id != db_user.id:
        await callback.answer(t("not_found", lang), show_alert=True)
        return
    if order.status not in ("pending", "under_review"):
        await answer_or_edit(
            callback,
            # Audit fix (4 Dec 2026): the raw status code leaked into
            # the message ("status: cancellation_requested") — show
            # the friendly label instead.
            t("cancel_not_allowed", lang, status=status_label(order.status, lang)),
            back_home_keyboard(lang),
        )
        return
    await state.update_data(order_id=order_id)
    await state.set_state(CancelStates.reason)
    await answer_or_edit(
        callback, t("cancel_reason", lang, order_id=order.order_number),
        # Audit fix (4 Dec 2026): this prompt had no keyboard — no
        # Back, no Home, only /start got the user out.
        back_home_keyboard(lang),
    )


@router.message(CancelStates.reason)
async def cancel_reason(
    message: Message, db_user, lang: str, session_factory, state: FSMContext,
):
    data = await state.get_data()
    try:
        async with session_factory() as session:
            req = await orders_svc.request_cancellation(
                session, db_user, int(data["order_id"]), message.text or ""
            )
            order = await orders_svc.get_order(session, int(data["order_id"]))
    except (ValidationError, orders_svc.DuplicateOrderError) as exc:
        await state.clear()
        await message.answer(f"❌ {exc}", reply_markup=home_keyboard(lang))
        return
    await state.clear()
    await message.answer(
        t("cancel_requested", lang, order_id=order.order_number),
        reply_markup=home_keyboard(lang),
    )
    # Audit fix (4 Dec 2026): cancellation requests were invisible to
    # every admin — no DM, no panel entry — even though the user was
    # told "the admin will review it". DM the admins with the order,
    # the user and the reason; approve/reject lives on the dashboard
    # Cancellations page.
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup  # noqa: PLC0415
    from app.bot.handlers.common import notify_admins  # noqa: PLC0415

    name = db_user.first_name or db_user.username or "-"
    admin_text = (
        "↩️ New cancellation request!\n"
        f"🆔 Order: {order.order_number}\n"
        f"👤 User: {name} (@{db_user.username or '-'})\n"
        f"📝 Reason: {req.reason}\n"
        "📌 Review it on the dashboard: Cancellations"
    )
    await notify_admins(
        message.bot, admin_text, session_factory=session_factory,
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(
                text="📋 View order", callback_data=f"admin:ord:view:{order.id}",
            ),
        ]]),
    )


@router.callback_query(F.data == "menu:cancel")
async def cb_cancel_menu(callback: CallbackQuery, db_user, lang: str, session_factory):
    async with session_factory() as session:
        result = await session.execute(
            select(Order)
            .where(Order.user_id == db_user.id)
            .where(Order.status.in_(["pending", "under_review"]))
            .order_by(Order.id.desc())
            .limit(10)
        )
        orders = list(result.scalars().all())
    if not orders:
        await answer_or_edit(callback, t("no_cancellable_orders", lang), back_home_keyboard(lang))
        return
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup  # noqa: PLC0415
    rows = [[InlineKeyboardButton(
        text=f"{o.order_number} • {status_label(o.status, lang)}",
        callback_data=f"ord:cancel:{o.id}",
    )] for o in orders]
    rows.append([
        InlineKeyboardButton(text=t("back", lang), callback_data="nav:back"),
        InlineKeyboardButton(text=t("home", lang), callback_data="nav:home"),
    ])
    await answer_or_edit(
        callback,
        "🚫 " + ("Choose an order to cancel:" if lang == "en" else "বাতিল করার অর্ডার বেছে নিন:"),
        InlineKeyboardMarkup(inline_keyboard=rows),
    )
