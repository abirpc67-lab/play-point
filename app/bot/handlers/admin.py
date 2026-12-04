"""PLAY POINT — Telegram /admin panel.

Every action checks a permission code and writes an audit log.
Money actions (approve deposit/withdrawal/order) go through the services,
which refuse double-processing. Users are notified of decisions.
"""
from __future__ import annotations

from decimal import Decimal

from aiogram import F, Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy import select

from app.bot.handlers.common import answer_or_edit, ask_user_for_code, ask_user_for_new_password
from app.bot.keyboards import admin_keyboard, admin_order_keyboard, admin_request_keyboard
from app.bot.display import status_label
from app.i18n import t
from app.models import (
    CancellationRequest,
    DepositRequest,
    Order,
    PaymentMethod,
    Product,
    User,
    WithdrawalRequest,
)
from app.security import AlreadyProcessedError, PermissionDeniedError, ValidationError
from app.services import admin as admin_svc
from app.services import free_accounts as free_acct_svc
from app.services import group_posts as group_posts_svc
from app.services import orders as orders_svc
from app.services import payments as payments_svc
from app.services import products as products_svc
from app.services import reports as reports_svc
from app.services import wallet as wallet_svc
from app.utils import dhaka_now, money_str, utcnow

router = Router()


class AdminProductStates(StatesGroup):
    name = State()
    kind = State()
    buy_price = State()
    sell_rate = State()


class AdminMethodStates(StatesGroup):
    name = State()
    account_number = State()
    instructions = State()


class AdminWithdrawalStates(StatesGroup):
    """Rejecting a withdrawal asks the admin for the reason first
    (owner order 2 Dec 2026) — the reason shows on the dashboard detail
    and is told to the user, so a rejection is never a mystery."""
    reason = State()


class AdminRejectStates(StatesGroup):
    """Same reason-first flow for deposit and order rejects (audit fix
    4 Dec 2026) — one shared state; the kind/id live in FSM data
    (reject_kind "dep"/"ord", reject_id)."""
    reason = State()


async def _check_admin(callback_or_msg, session_factory, permission: str | None = None) -> bool:
    """Return True when the sender is an admin (and has the permission)."""
    telegram_id = callback_or_msg.from_user.id
    lang = "en"
    async with session_factory() as session:
        if not await admin_svc.is_admin(session, telegram_id):
            return False
        if permission and not await admin_svc.has_permission(session, telegram_id, permission):
            return False
    return True


async def _deny(target, lang: str = "en") -> None:
    await answer_or_edit(target, t("admin_only", lang), None)


async def _notify(bot, telegram_id: int, text: str) -> None:
    try:
        await bot.send_message(telegram_id, text)
    except Exception:
        pass


@router.message(Command("admin"))
async def cmd_admin(message: Message, db_user, lang: str, session_factory):
    if not await _check_admin(message, session_factory):
        await _deny(message, lang)
        return
    async with session_factory() as session:
        stats = await admin_svc.admin_stats(session)
    text = t(
        "admin_dashboard", lang,
        users=stats["users"], active=stats["active_users"],
        orders=stats["orders"], pending=stats["pending_orders"],
        completed=stats["completed_orders"], cancelled=stats["cancelled_orders"],
        deposits=stats["pending_deposits"], withdrawals=stats["pending_withdrawals"],
        credits=stats["total_credits"],
        debits=stats["total_debits"],
        daily=stats["daily_orders"], monthly=stats["monthly_orders"],
    )
    await message.answer(text, reply_markup=admin_keyboard(lang))


# ---------------------------------------------------------------- users
@router.callback_query(F.data == "admin:users")
async def cb_admin_users(callback: CallbackQuery, lang: str, session_factory):
    if not await _check_admin(callback, session_factory, "users.view"):
        await _deny(callback, lang)
        return
    async with session_factory() as session:
        from app.services import users as users_svc  # noqa: PLC0415
        users = await users_svc.list_users(session, limit=10)
    rows = []
    for u in users:
        rows.append([InlineKeyboardButton(
            text=f"{'🟢' if u.status == 'active' else '🔴'} {u.username or u.first_name or u.telegram_id} ({status_label(u.status, lang)})",
            callback_data=f"admin:user:{u.id}",
        )])
    rows.append([InlineKeyboardButton(text="⬅️ Admin", callback_data="admin:home")])
    await answer_or_edit(
        callback, "👥 Users (latest 10)", InlineKeyboardMarkup(inline_keyboard=rows)
    )


@router.callback_query(F.data.startswith("admin:user:"))
async def cb_admin_user_detail(callback: CallbackQuery, lang: str, session_factory):
    if not await _check_admin(callback, session_factory, "users.view"):
        await _deny(callback, lang)
        return
    user_id = int(callback.data.split(":")[2])
    async with session_factory() as session:
        user = await session.get(User, user_id)
        summary = await wallet_svc.wallet_summary(session, user_id) if user else None
    if user is None:
        await callback.answer(t("not_found", lang), show_alert=True)
        return
    action = (
        "admin:user:suspend" if user.status == "active" else "admin:user:reactivate"
    )
    label = "🚫 Suspend" if user.status == "active" else "✅ Reactivate"
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=label, callback_data=f"{action}:{user.id}")],
        [InlineKeyboardButton(text="⬅️ Users", callback_data="admin:users")],
    ])
    text = (
        f"👤 {user.first_name or ''} (@{user.username or '-'})\n"
        f"🆔 {user.telegram_id}\n📌 Status: {status_label(user.status, lang)}\n"
        f"💰 Balance: {summary['available_str']} BDT (Pending: {summary['pending_str']})"
    )
    await answer_or_edit(callback, text, keyboard)


@router.callback_query(F.data.startswith("admin:user:suspend:"))
async def cb_admin_user_suspend(callback: CallbackQuery, lang: str, session_factory):
    if not await _check_admin(callback, session_factory, "users.suspend"):
        await _deny(callback, lang)
        return
    user_id = int(callback.data.split(":")[3])
    async with session_factory() as session:
        from app.services import users as users_svc  # noqa: PLC0415
        await users_svc.suspend_user(session, user_id, reason="Suspended by admin")
        await admin_svc.audit(session, callback.from_user.id, "user.suspend", f"user_id={user_id}")
    await callback.answer("Suspended")
    await cb_admin_users(callback, lang, session_factory)


@router.callback_query(F.data.startswith("admin:user:reactivate:"))
async def cb_admin_user_reactivate(callback: CallbackQuery, lang: str, session_factory):
    if not await _check_admin(callback, session_factory, "users.suspend"):
        await _deny(callback, lang)
        return
    user_id = int(callback.data.split(":")[3])
    async with session_factory() as session:
        from app.services import users as users_svc  # noqa: PLC0415
        await users_svc.reactivate_user(session, user_id)
        await admin_svc.audit(session, callback.from_user.id, "user.reactivate", f"user_id={user_id}")
    await callback.answer("Reactivated")
    await cb_admin_users(callback, lang, session_factory)


# ---------------------------------------------------------------- orders
@router.callback_query(F.data == "admin:orders")
async def cb_admin_orders(callback: CallbackQuery, lang: str, session_factory):
    if not await _check_admin(callback, session_factory, "orders.view"):
        await _deny(callback, lang)
        return
    async with session_factory() as session:
        orders = await orders_svc.search_orders(session, status="pending", limit=10)
        under = await orders_svc.search_orders(session, status="under_review", limit=10)
    rows = [
        [InlineKeyboardButton(
            text=f"{o.order_number} • {o.kind} • {money_str(o.total_amount)} BDT",
            callback_data=f"admin:ord:view:{o.id}",
        )]
        for o in (orders + under)
    ]
    if not rows:
        rows = [[InlineKeyboardButton(text="— No pending orders —", callback_data="admin:home")]]
    rows.append([InlineKeyboardButton(text="⬅️ Admin", callback_data="admin:home")])
    await answer_or_edit(
        callback, "📋 Pending / Under Review orders",
        InlineKeyboardMarkup(inline_keyboard=rows),
    )


@router.callback_query(F.data == "admin:cancellations")
async def cb_admin_cancellations(callback: CallbackQuery, lang: str, session_factory):
    # Audit fix (4 Dec 2026): cancellation requests were invisible in
    # the bot panel — no entry, even though admin_stats counts them.
    # Lists pending requests; approve/reject lives on the dashboard
    # Cancellations page (the order view here is read-only context).
    if not await _check_admin(callback, session_factory, "orders.view"):
        await _deny(callback, lang)
        return
    async with session_factory() as session:
        reqs = list((await session.execute(
            select(CancellationRequest)
            .where(CancellationRequest.status == "pending")
            .order_by(CancellationRequest.id.desc())
            .limit(10)
        )).scalars().all())
        orders = {}
        for r in reqs:
            order = await session.get(Order, r.order_id)
            if order is not None:
                orders[r.id] = order
    rows = [
        [InlineKeyboardButton(
            text=f"↩️ {orders[r.id].order_number} • {r.reason[:40]}",
            callback_data=f"admin:ord:view:{r.order_id}",
        )]
        for r in reqs if r.id in orders
    ]
    if not rows:
        rows = [[InlineKeyboardButton(text="— No pending cancellations —", callback_data="admin:home")]]
    rows.append([InlineKeyboardButton(text="⬅️ Admin", callback_data="admin:home")])
    await answer_or_edit(
        callback, "🚫 Pending cancellation requests",
        InlineKeyboardMarkup(inline_keyboard=rows),
    )


@router.callback_query(F.data.startswith("admin:ord:view:"))
async def cb_admin_order_view(callback: CallbackQuery, lang: str, session_factory):
    if not await _check_admin(callback, session_factory, "orders.view"):
        await _deny(callback, lang)
        return
    order_id = int(callback.data.split(":")[3])
    async with session_factory() as session:
        order = await orders_svc.get_order(session, order_id)
        user = await session.get(User, order.user_id) if order else None
    if order is None:
        await callback.answer(t("not_found", lang), show_alert=True)
        return
    from app.bot.handlers.orders import order_text  # noqa: PLC0415
    # Audit fix (4 Dec 2026): the user row may be gone (deleted user)
    # — the old code dereferenced it unconditionally and crashed.
    user_line = f"@{user.username or user.telegram_id}" if user else "-"
    text = order_text(order, lang) + f"\n👤 User: {user_line}"
    await answer_or_edit(callback, text, admin_order_keyboard(order.id))


@router.callback_query(F.data.startswith("admin:ord:approve:"))
async def cb_admin_order_approve(callback: CallbackQuery, lang: str, session_factory):
    if not await _check_admin(callback, session_factory, "orders.approve"):
        await _deny(callback, lang)
        return
    order_id = int(callback.data.split(":")[3])
    try:
        async with session_factory() as session:
            order = await orders_svc.set_order_status(
                session, order_id, "approved", callback.from_user.id, note="Approved by admin"
            )
            await admin_svc.audit(session, callback.from_user.id, "order.approve", f"order={order.order_number}")
            user = await session.get(User, order.user_id)
            method = await session.get(PaymentMethod, order.payment_method_id) if order.payment_method_id else None
            method_name = method.name if method else None
            product = await session.get(Product, order.product_id) if order.product_id else None
    except (ValidationError, AlreadyProcessedError) as exc:
        await callback.answer(str(exc), show_alert=True)
        return
    await _notify(callback.bot, user.telegram_id,
                  f"✅ Your order {order.order_number} was approved!")
    await group_posts_svc.post_payment_success(
        callback.bot, kind="order", ref=order.order_number,
        amount=order.total_amount, method_name=method_name,
        reference=order.payment_reference,
        proof_path=order.payment_proof_path,
        buyer_name=(user.first_name or user.username) if user else None,
        buyer_telegram_id=user.telegram_id if user else None,
        product_name=product.name if product else order.category,
        quantity=order.quantity,
    )
    await callback.answer("Approved ✅")
    await cb_admin_orders(callback, lang, session_factory)


@router.callback_query(F.data.startswith("admin:ord:reject:"))
async def cb_admin_order_reject(callback: CallbackQuery, lang: str, session_factory,
                               state: FSMContext):
    if not await _check_admin(callback, session_factory, "orders.approve"):
        await _deny(callback, lang)
        return
    order_id = int(callback.data.split(":")[3])
    # Audit fix (4 Dec 2026): rejections used to send the user a bare
    # "rejected, contact support" with no reason collected or stored.
    # Ask for the reason first — same pattern as withdrawal rejects.
    await state.update_data(reject_kind="ord", reject_id=order_id)
    await state.set_state(AdminRejectStates.reason)
    await answer_or_edit(
        callback,
        f"❌ Reject order #{order_id}?\n\nSend the rejection reason — the user will see it.\n"
        "Or tap below to reject without a reason.",
        InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="⏭️ No reason", callback_data=f"admin:reject_noreason:ord:{order_id}")],
            [InlineKeyboardButton(text="❌ Cancel", callback_data=f"admin:reject_cancel:ord:{order_id}")],
        ]),
    )


@router.callback_query(F.data.startswith("admin:reject_noreason:"))
async def cb_admin_reject_noreason(callback: CallbackQuery, lang: str,
                                   session_factory, state: FSMContext):
    if not await _check_admin(callback, session_factory, "finance.approve"):
        await _deny(callback, lang)
        return
    await state.clear()
    kind = callback.data.split(":")[2]
    item_id = int(callback.data.split(":")[3])
    await _finish_reject(callback, kind, item_id, "", session_factory, lang)


@router.callback_query(F.data.startswith("admin:reject_cancel:"))
async def cb_admin_reject_cancel(callback: CallbackQuery, lang: str,
                                 session_factory, state: FSMContext):
    if not await _check_admin(callback, session_factory, "finance.approve"):
        await _deny(callback, lang)
        return
    await state.clear()
    kind = callback.data.split(":")[2]
    await callback.answer("Cancelled")
    if kind == "dep":
        await cb_admin_deposits(callback, lang, session_factory)
    else:
        await cb_admin_orders(callback, lang, session_factory)


@router.message(StateFilter(AdminRejectStates.reason))
async def msg_admin_reject_reason(message: Message, session_factory, state: FSMContext):
    # A photo/sticker is not a reason — re-prompt and keep the state.
    if not (message.text or "").strip():
        await message.answer("✍️ Send the rejection reason as text — or tap ❌ Cancel.")
        return
    data = await state.get_data()
    kind = data.get("reject_kind")
    item_id = data.get("reject_id")
    reason = message.text.strip()
    await state.clear()
    if not kind or not item_id:
        return
    if not await _check_admin(message, session_factory, "finance.approve"):
        await _deny(message)
        return
    await _finish_reject(message, kind, item_id, reason, session_factory, "en")


async def _finish_reject(target, kind: str, item_id: int, reason: str,
                         session_factory, lang: str) -> None:
    """Shared tail of the deposit/order reject paths (typed reason or
    no reason): reject with the note, tell the user (with the reason),
    refresh the pending list."""
    is_callback = isinstance(target, CallbackQuery)
    admin_tid = target.from_user.id
    try:
        async with session_factory() as session:
            if kind == "dep":
                dep = await wallet_svc.reject_deposit(session, item_id, admin_tid, note=reason)
                user = await session.get(User, dep.user_id)
                label = f"Deposit #{dep.id}"
            else:
                order = await orders_svc.set_order_status(
                    session, item_id, "rejected", admin_tid,
                    note=reason or "Rejected by admin",
                )
                await admin_svc.audit(session, admin_tid, "order.reject", f"order={order.order_number}")
                user = await session.get(User, order.user_id)
                label = f"order {order.order_number}"
    except (ValidationError, AlreadyProcessedError) as exc:
        if is_callback:
            await target.answer(str(exc), show_alert=True)
        else:
            await target.answer(f"❌ {exc}")
        return
    dm = f"❌ Your {label} was rejected."
    if reason:
        dm += f" Reason: {reason}"
    await _notify(target.bot, user.telegram_id, dm)
    if is_callback:
        await target.answer("Rejected")
        if kind == "dep":
            await cb_admin_deposits(target, lang, session_factory)
        else:
            await cb_admin_orders(target, lang, session_factory)
    else:
        await target.answer(f"✅ {label} rejected." + (f" Reason: {reason}" if reason else ""))


# ---------------------------------------------------------------- deposits / withdrawals
@router.callback_query(F.data == "admin:deposits")
async def cb_admin_deposits(callback: CallbackQuery, lang: str, session_factory):
    if not await _check_admin(callback, session_factory, "finance.view"):
        await _deny(callback, lang)
        return
    async with session_factory() as session:
        rows = (await session.execute(
            select(DepositRequest).where(DepositRequest.status == "pending")
            .order_by(DepositRequest.id.desc()).limit(10)
        )).scalars().all()
    kb_rows = [[InlineKeyboardButton(
        text=f"#{r.id} • {money_str(r.amount)} BDT • ref {r.payment_reference or '-'}",
        callback_data=f"admin:dep:view:{r.id}",
    )] for r in rows]
    if not kb_rows:
        kb_rows = [[InlineKeyboardButton(text="— No pending deposits —", callback_data="admin:home")]]
    kb_rows.append([InlineKeyboardButton(text="⬅️ Admin", callback_data="admin:home")])
    await answer_or_edit(callback, "⬇️ Pending deposits", InlineKeyboardMarkup(inline_keyboard=kb_rows))


@router.callback_query(F.data.startswith("admin:dep:view:"))
async def cb_admin_deposit_view(callback: CallbackQuery, lang: str, session_factory):
    if not await _check_admin(callback, session_factory, "finance.view"):
        await _deny(callback, lang)
        return
    dep_id = int(callback.data.split(":")[3])
    async with session_factory() as session:
        dep = await session.get(DepositRequest, dep_id)
        user = await session.get(User, dep.user_id) if dep else None
    if dep is None:
        await callback.answer(t("not_found", lang), show_alert=True)
        return
    # Audit fix (4 Dec 2026): the detail showed no user at all — the
    # admin could not tell who deposited. Include the depositor.
    user_line = f"@{user.username or user.telegram_id}" if user else "-"
    text = (f"⬇️ Deposit #{dep.id}\n👤 User: {user_line}\n💰 {money_str(dep.amount)} BDT\n"
            f"🔢 Reference: {dep.payment_reference or '-'}\n📌 {status_label(dep.status, lang)}")
    await answer_or_edit(callback, text, admin_request_keyboard("dep", dep.id))


@router.callback_query(F.data.startswith("admin:dep:approve:"))
async def cb_admin_deposit_approve(callback: CallbackQuery, lang: str, session_factory):
    if not await _check_admin(callback, session_factory, "finance.approve"):
        await _deny(callback, lang)
        return
    dep_id = int(callback.data.split(":")[3])
    try:
        async with session_factory() as session:
            dep, _entry = await wallet_svc.approve_deposit(session, dep_id, callback.from_user.id)
            await admin_svc.audit(session, callback.from_user.id, "deposit.approve", f"deposit={dep.id}")
            user = await session.get(User, dep.user_id)
            method = await session.get(PaymentMethod, dep.payment_method_id)
            method_name = method.name if method else None
    except (ValidationError, AlreadyProcessedError) as exc:
        await callback.answer(str(exc), show_alert=True)
        return
    await _notify(callback.bot, user.telegram_id,
                  f"✅ Your deposit of {money_str(dep.amount)} BDT was approved and credited!")
    await group_posts_svc.post_payment_success(
        callback.bot, kind="deposit", ref=f"#{dep.id}",
        amount=dep.amount, method_name=method_name,
        reference=dep.payment_reference,
        proof_path=dep.payment_proof_path,
        buyer_name=(user.first_name or user.username) if user else None,
        buyer_telegram_id=user.telegram_id if user else None,
    )
    await callback.answer("Approved ✅")
    await cb_admin_deposits(callback, lang, session_factory)


@router.callback_query(F.data.startswith("admin:dep:reject:"))
async def cb_admin_deposit_reject(callback: CallbackQuery, lang: str, session_factory,
                                 state: FSMContext):
    if not await _check_admin(callback, session_factory, "finance.approve"):
        await _deny(callback, lang)
        return
    dep_id = int(callback.data.split(":")[3])
    # Audit fix (4 Dec 2026): rejections used to send the user a bare
    # "rejected" with no reason collected or stored. Ask first — same
    # pattern as withdrawal rejects.
    await state.update_data(reject_kind="dep", reject_id=dep_id)
    await state.set_state(AdminRejectStates.reason)
    await answer_or_edit(
        callback,
        f"❌ Reject deposit #{dep_id}?\n\nSend the rejection reason — the user will see it.\n"
        "Or tap below to reject without a reason.",
        InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="⏭️ No reason", callback_data=f"admin:reject_noreason:dep:{dep_id}")],
            [InlineKeyboardButton(text="❌ Cancel", callback_data=f"admin:reject_cancel:dep:{dep_id}")],
        ]),
    )


@router.callback_query(F.data == "admin:free_accounts")
async def cb_admin_free_accounts(callback: CallbackQuery, lang: str, session_factory):
    """Pending free Play Points account requests (owner enables Play
    Points himself, then approves here)."""
    if not await _check_admin(callback, session_factory, "finance.view"):
        await _deny(callback, lang)
        return
    async with session_factory() as session:
        rows = await free_acct_svc.list_requests(session, status="pending", limit=10)
    kb_rows = [[InlineKeyboardButton(
        text=f"FA-{r.id} • {r.email}",
        callback_data=f"admin:fa:view:{r.id}",
    )] for r in rows]
    if not kb_rows:
        kb_rows = [[InlineKeyboardButton(text="— No pending requests —", callback_data="admin:home")]]
    kb_rows.append([InlineKeyboardButton(text="⬅️ Admin", callback_data="admin:home")])
    await answer_or_edit(
        callback, "🎮 Pending free Play Points accounts",
        InlineKeyboardMarkup(inline_keyboard=kb_rows))


@router.callback_query(F.data.startswith("admin:fa:view:"))
async def cb_admin_free_account_view(callback: CallbackQuery, lang: str, session_factory):
    if not await _check_admin(callback, session_factory, "finance.view"):
        await _deny(callback, lang)
        return
    req_id = int(callback.data.split(":")[3])
    async with session_factory() as session:
        req = await free_acct_svc.get_request(session, req_id)
        user = await session.get(User, req.user_id) if req else None
        product = await session.get(Product, req.product_id) if req and req.product_id else None
    if req is None:
        await callback.answer(t("not_found", lang), show_alert=True)
        return
    # Audit fix (4 Dec 2026): a deleted user row crashed this view
    # (user dereferenced unconditionally below).
    user_line = f"@{user.username or user.telegram_id} ({user.telegram_id})" if user else "-"
    text = (f"🎮 Free account FA-{req.id}\n"
            f"👤 {user_line}\n"
            f"🌍 Country: {product.name if product else '—'}\n"
            f"📧 Email: {req.email}\n"
            f"🔑 Password: {free_acct_svc.display_password(req.password)}"
            f"{' ❌ WRONG' if req.password_incorrect else ''}"
            f"{f' (attempts: {req.password_attempts})' if req.password_attempts else ''}\n"
            f"🔐 Code: {req.code_type or '—'}"
            f"{' → ' + (req.code_value or '⏳ waiting…') if req.code_requested_at is not None else ''}\n"
            f"🚪 Logged out: {'✅ Yes' if req.logged_out else '❌ Not yet'}\n"
            f"📌 {status_label(req.status, lang)}")
    await answer_or_edit(callback, text, admin_request_keyboard("fa", req.id))


@router.callback_query(F.data.startswith("admin:fa:code:"))
async def cb_admin_free_account_code(callback: CallbackQuery, lang: str, session_factory):
    """One-tap code request from the admin DM (smart batch 3 #30):
    the button names the code type (OTP / Yes / Backup / Other).
    The old single-button format (admin:fa:code:{id}) still works
    and defaults to OTP."""
    if not await _check_admin(callback, session_factory, "finance.approve"):
        await _deny(callback, lang)
        return
    parts = callback.data.split(":")
    if len(parts) == 5 and parts[3] in free_acct_svc.CODE_TYPES:
        code_type, req_id = parts[3], int(parts[4])
    else:
        code_type, req_id = "otp", int(parts[3])
    try:
        async with session_factory() as session:
            req = await free_acct_svc.request_code(session, req_id, callback.from_user.id, code_type)
            user = await session.get(User, req.user_id)
    except (ValidationError, AlreadyProcessedError) as exc:
        await callback.answer(str(exc), show_alert=True)
        return
    await ask_user_for_code(callback.bot, user, req)
    await callback.answer("Code requested ✅ — the user was asked to send it")
    await cb_admin_free_account_view(callback, lang, session_factory)


@router.callback_query(F.data.startswith("admin:fa:badpass:"))
async def cb_admin_free_account_badpass(callback: CallbackQuery, lang: str, session_factory):
    """The password does not log in. One wrong password costs the user
    nothing — mark it and the bot auto-asks them to reset (Forgot
    password) and send the NEW password."""
    if not await _check_admin(callback, session_factory, "finance.approve"):
        await _deny(callback, lang)
        return
    req_id = int(callback.data.split(":")[3])
    try:
        async with session_factory() as session:
            req = await free_acct_svc.mark_password_incorrect(
                session, req_id, callback.from_user.id)
            user = await session.get(User, req.user_id)
    except (ValidationError, AlreadyProcessedError) as exc:
        await callback.answer(str(exc), show_alert=True)
        return
    await ask_user_for_new_password(callback.bot, user, req)
    await callback.answer("Marked wrong password ✅ — the user was asked for a new one")
    await cb_admin_free_account_view(callback, lang, session_factory)


@router.callback_query(F.data.startswith("admin:fa:approve:"))
async def cb_admin_free_account_approve(callback: CallbackQuery, lang: str, session_factory):
    if not await _check_admin(callback, session_factory, "finance.approve"):
        await _deny(callback, lang)
        return
    req_id = int(callback.data.split(":")[3])
    try:
        async with session_factory() as session:
            req = await free_acct_svc.approve_request(session, req_id, callback.from_user.id)
            await admin_svc.audit(session, callback.from_user.id, "free_account.approve", f"free_account={req.id}")
            user = await session.get(User, req.user_id)
            product = await session.get(Product, req.product_id) if req.product_id else None
    except (ValidationError, AlreadyProcessedError) as exc:
        await callback.answer(str(exc), show_alert=True)
        return
    await _notify(callback.bot, user.telegram_id,
                  t("free_pp_approved_user", user.language or "en"))
    # Audit fix (4 Dec 2026): the bot-panel approve path never passed
    # perks_fee_bdt, so a Perks-paid (20 BDT) approval posted
    # "Total: FREE" to both groups — the dashboard path passes it.
    await group_posts_svc.post_free_account_approved(
        callback.bot, req_id=req.id,
        country_name=product.name if product else "Play Points",
        buyer_name=(user.first_name or user.username) if user else None,
        buyer_telegram_id=user.telegram_id if user else None,
        perks_fee_bdt=req.perks_fee_bdt if req.perks_enabled else None,
    )
    await callback.answer("Approved ✅")
    await cb_admin_free_accounts(callback, lang, session_factory)


@router.callback_query(F.data.startswith("admin:fa:reject:"))
async def cb_admin_free_account_reject(callback: CallbackQuery, lang: str, session_factory):
    if not await _check_admin(callback, session_factory, "finance.approve"):
        await _deny(callback, lang)
        return
    req_id = int(callback.data.split(":")[3])
    try:
        async with session_factory() as session:
            req = await free_acct_svc.reject_request(session, req_id, callback.from_user.id)
            user = await session.get(User, req.user_id)
    except (ValidationError, AlreadyProcessedError) as exc:
        await callback.answer(str(exc), show_alert=True)
        return
    await _notify(callback.bot, user.telegram_id,
                  t("free_pp_rejected_user", user.language or "en"))
    await callback.answer("Rejected")
    await cb_admin_free_accounts(callback, lang, session_factory)


@router.callback_query(F.data == "admin:withdrawals")
async def cb_admin_withdrawals(callback: CallbackQuery, lang: str, session_factory):
    if not await _check_admin(callback, session_factory, "finance.view"):
        await _deny(callback, lang)
        return
    async with session_factory() as session:
        rows = (await session.execute(
            select(WithdrawalRequest).where(WithdrawalRequest.status == "pending")
            .order_by(WithdrawalRequest.id.desc()).limit(10)
        )).scalars().all()
    kb_rows = [[InlineKeyboardButton(
        text=f"#{r.id} • {money_str(r.amount)} BDT",
        callback_data=f"admin:wd:view:{r.id}",
    )] for r in rows]
    if not kb_rows:
        kb_rows = [[InlineKeyboardButton(text="— No pending withdrawals —", callback_data="admin:home")]]
    kb_rows.append([InlineKeyboardButton(text="⬅️ Admin", callback_data="admin:home")])
    await answer_or_edit(callback, "⬆️ Pending withdrawals", InlineKeyboardMarkup(inline_keyboard=kb_rows))


@router.callback_query(F.data.startswith("admin:wd:view:"))
async def cb_admin_withdrawal_view(callback: CallbackQuery, lang: str, session_factory):
    if not await _check_admin(callback, session_factory, "finance.view"):
        await _deny(callback, lang)
        return
    wd_id = int(callback.data.split(":")[3])
    async with session_factory() as session:
        wd = await session.get(WithdrawalRequest, wd_id)
        user = await session.get(User, wd.user_id) if wd else None
        method = await session.get(PaymentMethod, wd.payment_method_id) if wd else None
    if wd is None:
        await callback.answer(t("not_found", lang), show_alert=True)
        return
    text = (f"⬆️ Withdrawal #{wd.id}\n"
            f"👤 User: {(user.first_name or user.username) if user else '-'} (@{user.username if user else '-'})\n"
            f"💰 {money_str(wd.amount)} BDT\n"
            f"💳 Method: {method.name if method else '-'}\n"
            f"🔢 Account: {wd.account_number or '-'}\n"
            f"{f'📝 Reason: {wd.review_note}\n' if wd.review_note else ''}"
            f"📌 {status_label(wd.status, lang)}")
    await answer_or_edit(callback, text, admin_request_keyboard("wd", wd.id))


@router.callback_query(F.data.startswith("admin:wd:approve:"))
async def cb_admin_withdrawal_approve(callback: CallbackQuery, lang: str, session_factory):
    if not await _check_admin(callback, session_factory, "finance.approve"):
        await _deny(callback, lang)
        return
    wd_id = int(callback.data.split(":")[3])
    try:
        async with session_factory() as session:
            wd, _entry = await wallet_svc.approve_withdrawal(session, wd_id, callback.from_user.id)
            await admin_svc.audit(session, callback.from_user.id, "withdrawal.approve", f"withdrawal={wd.id}")
            user = await session.get(User, wd.user_id)
            method = await session.get(PaymentMethod, wd.payment_method_id)
            method_name = method.name if method else None
            summary = await wallet_svc.wallet_summary(session, wd.user_id)
            low_balance = summary["available"] < Decimal("100")
    except (ValidationError, AlreadyProcessedError) as exc:
        await callback.answer(str(exc), show_alert=True)
        return
    await _notify(callback.bot, user.telegram_id,
                  f"✅ Your withdrawal of {money_str(wd.amount)} BDT was approved!")
    if low_balance:
        await _notify(callback.bot, user.telegram_id, t("low_balance", user.language or "en"))
    await group_posts_svc.post_payment_success(
        callback.bot, kind="withdrawal", ref=f"#{wd.id}",
        amount=wd.amount, method_name=method_name,
        account_number=wd.account_number,
        buyer_name=(user.first_name or user.username) if user else None,
        buyer_telegram_id=user.telegram_id if user else None,
    )
    await callback.answer("Approved ✅")
    await cb_admin_withdrawals(callback, lang, session_factory)


@router.callback_query(F.data.startswith("admin:wd:reject:"))
async def cb_admin_withdrawal_reject(callback: CallbackQuery, lang: str, session_factory,
                                     state: FSMContext):
    if not await _check_admin(callback, session_factory, "finance.approve"):
        await _deny(callback, lang)
        return
    wd_id = int(callback.data.split(":")[3])
    # Ask for the rejection reason first — it is stored on the request,
    # shown on the dashboard detail, and told to the user.
    await state.update_data(wd_id=wd_id)
    await state.set_state(AdminWithdrawalStates.reason)
    await answer_or_edit(
        callback,
        f"❌ Reject withdrawal #{wd_id}?\n\nSend the rejection reason — the user will see it.\n"
        "Or tap below to reject without a reason.",
        InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="⏭️ No reason", callback_data=f"admin:wd:reject_noreason:{wd_id}")],
            [InlineKeyboardButton(text="❌ Cancel", callback_data=f"admin:wd:reject_cancel:{wd_id}")],
        ]),
    )


@router.callback_query(F.data.startswith("admin:wd:reject_cancel:"))
async def cb_admin_withdrawal_reject_cancel(callback: CallbackQuery, lang: str,
                                            session_factory, state: FSMContext):
    # Audit fix (4 Dec 2026): this handler had no permission check —
    # anyone could clear the admin's reject-reason state.
    if not await _check_admin(callback, session_factory, "finance.approve"):
        await _deny(callback, lang)
        return
    await state.clear()
    await callback.answer("Cancelled")
    await cb_admin_withdrawals(callback, lang, session_factory)


@router.callback_query(F.data.startswith("admin:wd:reject_noreason:"))
async def cb_admin_withdrawal_reject_noreason(callback: CallbackQuery, lang: str,
                                              session_factory, state: FSMContext):
    if not await _check_admin(callback, session_factory, "finance.approve"):
        await _deny(callback, lang)
        return
    await state.clear()
    wd_id = int(callback.data.split(":")[3])
    await _finish_withdrawal_reject(callback, wd_id, "", session_factory, lang)


@router.message(StateFilter(AdminWithdrawalStates.reason))
async def msg_admin_withdrawal_reject_reason(message: Message, session_factory,
                                             state: FSMContext):
    # Audit fix (4 Dec 2026): a photo/sticker in this state used to
    # REJECT the withdrawal with an empty reason (message.text is None
    # for non-text). Non-text now re-prompts and keeps the state.
    if not (message.text or "").strip():
        await message.answer("✍️ Send the rejection reason as text — or tap ❌ Cancel.")
        return
    data = await state.get_data()
    wd_id = data.get("wd_id")
    reason = message.text.strip()
    await state.clear()
    if not wd_id:
        return
    if not await _check_admin(message, session_factory, "finance.approve"):
        await _deny(message)
        return
    await _finish_withdrawal_reject(message, wd_id, reason, session_factory, "en")


async def _finish_withdrawal_reject(target, wd_id: int, reason: str,
                                    session_factory, lang: str) -> None:
    """Shared tail of the bot withdrawal-reject paths (typed reason or
    no reason): reject with the note, tell the user (with the reason),
    refresh the pending list."""
    is_callback = isinstance(target, CallbackQuery)
    admin_tid = target.from_user.id
    try:
        async with session_factory() as session:
            wd = await wallet_svc.reject_withdrawal(session, wd_id, admin_tid, note=reason)
            user = await session.get(User, wd.user_id)
    except (ValidationError, AlreadyProcessedError) as exc:
        if is_callback:
            await target.answer(str(exc), show_alert=True)
        else:
            await target.answer(f"❌ {exc}")
        return
    dm = "❌ Your withdrawal request was rejected."
    if reason:
        dm += f" Reason: {reason}"
    await _notify(target.bot, user.telegram_id, dm)
    if is_callback:
        await target.answer("Rejected")
        await cb_admin_withdrawals(target, lang, session_factory)
    else:
        await target.answer(f"✅ Withdrawal #{wd_id} rejected." + (f" Reason: {reason}" if reason else ""))


# ---------------------------------------------------------------- products
@router.callback_query(F.data == "admin:products")
async def cb_admin_products(callback: CallbackQuery, lang: str, session_factory):
    if not await _check_admin(callback, session_factory, "products.manage"):
        await _deny(callback, lang)
        return
    async with session_factory() as session:
        products = await products_svc.list_products(session, active_only=False)
    # Audit fix (4 Dec 2026): product rows were buttons with
    # callback_data "admin:prod:<id>" for which NO handler exists —
    # every tap spun with no feedback. There is no product view/edit
    # screen, so render the list as plain text rows instead.
    lines = [f"{'🟢' if p.is_active else '🔴'} {p.name} ({p.kind})" for p in products]
    rows = [[InlineKeyboardButton(text="➕ Add product", callback_data="admin:prod:add")]]
    rows.append([InlineKeyboardButton(text="⬅️ Admin", callback_data="admin:home")])
    await answer_or_edit(
        callback, "📦 Products\n\n" + ("\n".join(lines) if lines else "—"),
        InlineKeyboardMarkup(inline_keyboard=rows),
    )


@router.callback_query(F.data == "admin:prod:add")
async def cb_admin_product_add(
    callback: CallbackQuery, lang: str, session_factory, state: FSMContext,
):
    if not await _check_admin(callback, session_factory, "products.manage"):
        await _deny(callback, lang)
        return
    await state.set_state(AdminProductStates.name)
    await answer_or_edit(callback, "✍️ Product name?", None)


@router.message(AdminProductStates.name)
async def admin_product_name(message: Message, state: FSMContext):
    # Audit fix (4 Dec 2026): a photo/sticker here crashed on
    # message.text.strip() (None) and left the admin stuck in state.
    name = (message.text or "").strip()
    if not name:
        await message.answer("✍️ Product name? (send text)")
        return
    await state.update_data(name=name[:128])
    await state.set_state(AdminProductStates.kind)
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🛒 Buy", callback_data="aprod:kind:buy"),
            InlineKeyboardButton(text="🎮 Play Credit", callback_data="aprod:kind:play_credit"),
            InlineKeyboardButton(text="💎 GPC", callback_data="aprod:kind:gpc"),
        ]
    ])
    await message.answer("Choose the product kind:", reply_markup=keyboard)


@router.callback_query(F.data.startswith("aprod:kind:"), StateFilter(AdminProductStates.kind))
async def cb_admin_product_kind(callback: CallbackQuery, state: FSMContext):
    kind = callback.data.split(":")[2]
    await state.update_data(kind=kind)
    await state.set_state(AdminProductStates.buy_price)
    await answer_or_edit(
        callback,
        "💰 Buy price per point in BDT (or send 'skip' if this is a sell-only product):",
        None,
    )


@router.callback_query(F.data.startswith("aprod:kind:"))
async def cb_admin_product_kind_stale(callback: CallbackQuery, lang: str):
    # Audit fix (4 Dec 2026): same stale-after-restart problem as the
    # wallet buttons — the filtered handler above wins while the state
    # is alive; this fallback answers when it is gone.
    await callback.answer(t("session_expired", lang), show_alert=True)


@router.message(AdminProductStates.buy_price)
async def admin_product_buy_price(message: Message, state: FSMContext):
    text = (message.text or "").strip().lower()
    if text != "skip":
        try:
            from decimal import Decimal  # noqa: PLC0415
            value = Decimal(text)
            if value <= 0:
                raise ValueError
            await state.update_data(buy_price=str(value))
        except Exception:
            await message.answer("❌ Invalid price. Send a positive number or 'skip'.")
            return
    await state.set_state(AdminProductStates.sell_rate)
    await message.answer(
        "💸 Sell rate per point in BDT (or send 'skip' if this is a buy-only product):"
    )


@router.message(AdminProductStates.sell_rate)
async def admin_product_sell_rate(
    message: Message, lang: str, session_factory, state: FSMContext,
):
    text = (message.text or "").strip().lower()
    sell_rate = None
    if text != "skip":
        try:
            from decimal import Decimal  # noqa: PLC0415
            value = Decimal(text)
            if value <= 0:
                raise ValueError
            sell_rate = str(value)
        except Exception:
            await message.answer("❌ Invalid rate. Send a positive number or 'skip'.")
            return
    data = await state.get_data()
    async with session_factory() as session:
        product = await products_svc.create_product(
            session, data["name"], data["kind"]
        )
        await products_svc.set_price(
            session, product.id,
            buy_price=data.get("buy_price"), sell_rate=sell_rate,
        )
    await state.clear()
    await message.answer(f"✅ Product '{data['name']}' created with prices set.")


# ---------------------------------------------------------------- payment methods (admin)
@router.callback_query(F.data == "admin:paymethods")
async def cb_admin_paymethods(callback: CallbackQuery, lang: str, session_factory):
    if not await _check_admin(callback, session_factory, "payments.manage"):
        await _deny(callback, lang)
        return
    async with session_factory() as session:
        methods = await payments_svc.list_payment_methods(session, active_only=False)
    # Audit fix (4 Dec 2026): every method row was a button with
    # callback_data "admin:paymethods" that just re-rendered the same
    # list — no way to view/edit a method. Render as plain text rows.
    lines = [f"{'🟢' if m.is_active else '🔴'} {m.name}" for m in methods]
    rows = [[InlineKeyboardButton(text="➕ Add method", callback_data="admin:method:add")]]
    rows.append([InlineKeyboardButton(text="⬅️ Admin", callback_data="admin:home")])
    await answer_or_edit(
        callback, "💳 Payment methods\n\n" + ("\n".join(lines) if lines else "—"),
        InlineKeyboardMarkup(inline_keyboard=rows),
    )


@router.callback_query(F.data == "admin:method:add")
async def cb_admin_method_add(callback: CallbackQuery, lang: str, session_factory, state: FSMContext):
    if not await _check_admin(callback, session_factory, "payments.manage"):
        await _deny(callback, lang)
        return
    await state.set_state(AdminMethodStates.name)
    await answer_or_edit(callback, "✍️ Payment method name? (bKash / Nagad / Rocket / Bank Transfer / Other)", None)


@router.message(AdminMethodStates.name)
async def admin_method_name(message: Message, state: FSMContext):
    # Audit fix (4 Dec 2026): a photo/sticker here crashed on
    # message.text.strip() (None) and left the admin stuck in state.
    name = (message.text or "").strip()
    if not name:
        await message.answer("✍️ Payment method name? (send text)")
        return
    await state.update_data(name=name[:64])
    await state.set_state(AdminMethodStates.account_number)
    await message.answer("🔢 Account number for this method?")


@router.message(AdminMethodStates.account_number)
async def admin_method_account(message: Message, state: FSMContext):
    # Audit fix (4 Dec 2026): a photo/sticker here crashed on
    # message.text.strip() (None) and left the admin stuck in state.
    account = (message.text or "").strip()
    if not account:
        await message.answer("🔢 Account number for this method? (send text)")
        return
    await state.update_data(account_number=account[:64])
    await state.set_state(AdminMethodStates.instructions)
    await message.answer("📝 Payment instructions for users? (or send 'skip')")


@router.message(AdminMethodStates.instructions)
async def admin_method_instructions(
    message: Message, session_factory, state: FSMContext,
):
    text = (message.text or "").strip()
    data = await state.get_data()
    async with session_factory() as session:
        await payments_svc.create_payment_method(
            session, data["name"],
            account_number=data["account_number"],
            instructions=None if text.lower() == "skip" else text,
        )
    await state.clear()
    await message.answer(f"✅ Payment method '{data['name']}' added.")


# ---------------------------------------------------------------- reports / system / home
@router.callback_query(F.data == "admin:reports")
async def cb_admin_reports(callback: CallbackQuery, lang: str, session_factory):
    if not await _check_admin(callback, session_factory, "reports.view"):
        await _deny(callback, lang)
        return
    async with session_factory() as session:
        stats = await admin_svc.admin_stats(session)
        # Audit fix (4 Dec 2026): "Today" / "This month" are Dhaka
        # days — the old code used UTC, so 00:00–05:59 Dhaka activity
        # counted in the wrong day/month.
        now_dhaka = dhaka_now()
        daily = await reports_svc.daily_report(session, now_dhaka)
        monthly = await reports_svc.monthly_report(session, now_dhaka.year, now_dhaka.month)
    text = (
        f"📊 Reports\n\n📅 Today: {daily['orders']} orders, "
        f"{daily['completed_orders']} completed, {daily['completed_volume_bdt']} BDT, "
        f"{daily['new_users']} new users\n"
        f"🗓️ This month: {monthly['orders']} orders, "
        f"{monthly['completed_orders']} completed, {monthly['completed_volume_bdt']} BDT\n"
        f"👥 Users: {stats['users']} | 📋 Orders: {stats['orders']}"
    )
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="📥 Orders CSV", callback_data="admin:csv:orders"),
            InlineKeyboardButton(text="📥 Transactions CSV", callback_data="admin:csv:transactions"),
        ],
        [
            InlineKeyboardButton(text="📥 Users CSV", callback_data="admin:csv:users"),
        ],
        [InlineKeyboardButton(text="⬅️ Admin", callback_data="admin:home")],
    ])
    await answer_or_edit(callback, text, keyboard)


@router.callback_query(F.data.startswith("admin:csv:"))
async def cb_admin_csv(callback: CallbackQuery, lang: str, session_factory):
    # Audit fix (4 Dec 2026): CSV export had no permission check —
    # anyone could download the full users/orders/transactions.
    if not await _check_admin(callback, session_factory, "reports.view"):
        await _deny(callback, lang)
        return
    kind = callback.data.split(":")[2]
    async with session_factory() as session:
        if kind == "orders":
            content, name = await reports_svc.orders_csv(session), "orders.csv"
        elif kind == "transactions":
            content, name = await reports_svc.transactions_csv(session), "transactions.csv"
        else:
            content, name = await reports_svc.users_csv(session), "users.csv"
    import io  # noqa: PLC0415
    from aiogram.types import BufferedInputFile  # noqa: PLC0415
    await callback.answer()
    await callback.message.answer_document(
        BufferedInputFile(content.encode("utf-8"), filename=name),
        caption=f"📥 {name}",
    )


@router.callback_query(F.data == "admin:system")
async def cb_admin_system(callback: CallbackQuery, lang: str, session_factory):
    if not await _check_admin(callback, session_factory, "system.manage"):
        await _deny(callback, lang)
        return
    async with session_factory() as session:
        maint = await admin_svc.maintenance_enabled(session)
    toggle = "🟢 Turn maintenance OFF" if maint else "🔴 Turn maintenance ON"
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text=toggle,
            callback_data="admin:maint:off" if maint else "admin:maint:on",
        )],
        [InlineKeyboardButton(text="⬅️ Admin", callback_data="admin:home")],
    ])
    await answer_or_edit(
        callback,
        f"⚙️ System\n\nMaintenance mode: {'ON' if maint else 'OFF'}",
        keyboard,
    )


@router.callback_query(F.data.startswith("admin:maint:"))
async def cb_admin_maint(callback: CallbackQuery, lang: str, session_factory):
    if not await _check_admin(callback, session_factory, "system.manage"):
        await _deny(callback, lang)
        return
    value = "true" if callback.data.endswith(":on") else "false"
    async with session_factory() as session:
        await admin_svc.set_setting(session, "maintenance_mode", value)
        await admin_svc.audit(session, callback.from_user.id, "system.maintenance", value)
    await callback.answer(f"Maintenance {'ON' if value == 'true' else 'OFF'}")
    await cb_admin_system(callback, lang, session_factory)


@router.callback_query(F.data == "admin:home")
async def cb_admin_home(callback: CallbackQuery, lang: str, session_factory,
                      state: FSMContext):
    if not await _check_admin(callback, session_factory):
        await _deny(callback, lang)
        return
    # Audit fix (4 Dec 2026): tapping ⬅️ Admin abandons any in-progress
    # admin flow (e.g. a withdrawal reject reason) — clear the state so
    # the next text the admin sends is not consumed as that reason.
    await state.clear()
    async with session_factory() as session:
        stats = await admin_svc.admin_stats(session)
    text = t(
        "admin_dashboard", lang,
        users=stats["users"], active=stats["active_users"],
        orders=stats["orders"], pending=stats["pending_orders"],
        completed=stats["completed_orders"], cancelled=stats["cancelled_orders"],
        deposits=stats["pending_deposits"], withdrawals=stats["pending_withdrawals"],
        credits=stats["total_credits"],
        debits=stats["total_debits"],
        daily=stats["daily_orders"], monthly=stats["monthly_orders"],
    )
    await answer_or_edit(callback, text, admin_keyboard(lang))
