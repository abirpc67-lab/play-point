"""PLAY POINT — Free Items menu (Avira link flow + free Play Points accounts).

Avira (owner order 30 Nov 19:12): link flow — the bot gives the user
Avira's official 92-day Prime trial link; the user completes the signup
on Avira's page (email -> activation mail -> Accept and install ->
password -> download). Full auto-submit from the bot is impossible:
Avira's form has reCAPTCHA and the VM egress proxy blocks headless
browsers (tested 30 Nov 19:05-19:15). The stock system (FreeVpnStock
table + free_vpn service) stays dormant in the background and can be
re-enabled if the owner stocks accounts later.

Avira claim (owner order 4 Dec 2026): the link flow never tells the
bot anyone took it, so the trial link is GATED behind the claim
button — the card shows no link, only "🎁 Avira Free নিন". One tap
records the claim (FreeItemClaim, one per user FOREVER), auto-
approves it (no admin step, no admin DM), auto-posts to the
Payment Proof group ONLY, and only then reveals the link. A repeat
tap records nothing and posts nothing — it just shows the link
again, so a user who lost the link can retrieve it. The bot cannot
verify the Avira signup itself (Avira never notifies it); the claim
tap is the "took it" signal.

Free Play Points Account (owner order 1 Dec 14:05, USA-only 1 Dec 14:49):
the user picks one of the 6 Play Credit countries, gives a Google email
+ password. FREE is USA-only — any other country costs 50 BDT and the
bot offers the Buy flow for that country instead of a free request.
bot NEVER logs in anywhere — the owner takes the credentials from the
admin DM / dashboard, logs in on his own phone, enables Play Points,
then approves from the dashboard. One free account per user, enforced
in the service. The password message is deleted from the chat right
after it is saved, and the password is shown only to admins.

Play Points Perks (owner order 4 Dec 2026): optional add-on, 20 BDT
one-time, offered AFTER the password and BEFORE confirm (step 4 of 5).
The user either pays by TrxID + screenshot (method -> reference ->
screenshot -> confirm) or continues free. The admin verifies the Perks
payment at the same approval step as the account.
"""
from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from app.bot.handlers.common import answer_or_edit, notify_admins, notify_admins_with_photo
from app.bot.keyboards import (
    admin_request_keyboard,
    back_home_keyboard,
    free_items_keyboard,
    free_perks_keyboard,
    free_perks_method_keyboard,
    free_perks_payment_keyboard,
)
from app.i18n import t
from app.models import PaymentMethod, Product, User
from app.security import ValidationError
from app.services import free_accounts as free_acct_svc
from app.services import free_claims as free_claims_svc
from app.services import free_items as free_items_svc
from app.services import group_posts as group_posts_svc
from app.services import payments as payments_svc
from app.services import products as products_svc
from app.services import proofs as proofs_svc
from app.utils import money_str

AVIRA_TRIAL_URL = "https://campaigns.avira.com/en/crm/trial/prime-trial-3m"

router = Router()


class FreeAccountStates(StatesGroup):
    email = State()
    password = State()
    perks = State()  # choosing Perks ON (20 BDT) or continue free
    perks_method = State()  # payment method picker for the Perks fee
    perks_reference = State()  # TrxID for the Perks fee
    perks_screenshot = State()  # payment screenshot for the Perks fee
    confirm = State()
    waiting_code = State()  # user is sending the login code the admin asked for
    new_password = State()  # user is sending a NEW password after a wrong one


# The free-account flow, in order (owner order 4 Dec 2026): Perks is
# step 4, between the password and confirm.
_FREE_STEPS = ["country", "email", "password", "perks", "confirm"]


def _free_step_prefix(lang: str, step: str) -> str:
    """'ধাপ 2/৫' — step number in the 5-step free-account flow."""
    return t("buy_step_label", lang, n=_FREE_STEPS.index(step) + 1, total=len(_FREE_STEPS))


def _looks_like_email(text: str) -> bool:
    """Light check for the prompt step; the service re-validates strictly."""
    text = (text or "").strip()
    if "@" not in text or " " in text:
        return False
    local, _, domain = text.partition("@")
    return bool(local) and "." in domain


@router.callback_query(F.data == "menu:free_items")
async def cb_free_items_menu(callback: CallbackQuery, lang: str, state: FSMContext):
    await state.clear()
    await answer_or_edit(
        callback,
        "🎁 " + t("choose_free_item", lang),
        free_items_keyboard(lang),
    )


@router.callback_query(F.data == "free:avira")
async def cb_free_avira(callback: CallbackQuery, db_user, lang: str, session_factory):
    """Avira card (owner order 4 Dec 2026, loophole fix): the trial
    link is GATED behind the claim button — the card shows NO link,
    only "🎁 Claim Avira Free". A user who taps the link straight
    from the card and leaves without claiming was the loophole: no
    claim, no group post. Now the link appears only after claiming.
    (The bot cannot verify the Avira signup itself — Avira never
    notifies it — so the claim tap is the "took it" signal.)

    Free-attempt guard (owner order 4 Dec 2026): a user who already
    claimed sees the link + the already-claimed note right away —
    no second claim, no second post, no dead end."""
    async with session_factory() as session:
        already = await free_claims_svc.has_used(
            session, db_user.id, free_claims_svc.AVIRA_ITEM_KEY
        )
    if already:
        await answer_or_edit(
            callback,
            t("free_avira_already_claimed", lang) + "\n\n"
            + t("free_item_avira_detail", lang),
            _avira_link_keyboard(lang),
        )
        return
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t("free_avira_claim_button", lang),
                              callback_data="free:avira:claimed")],
        *back_home_keyboard(lang).inline_keyboard,
    ])
    await answer_or_edit(
        callback,
        t("free_item_avira_detail", lang)
        + "\n\n" + t("free_avira_claim_first", lang),
        keyboard,
    )


def _avira_link_keyboard(lang: str) -> InlineKeyboardMarkup:
    """Keyboard that reveals the trial link — shown ONLY after a
    claim (first tap) or to a user who already claimed (repeat tap
    retrieving a lost link). Never on the pre-claim card."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t("free_trial_link", lang), url=AVIRA_TRIAL_URL)],
        *back_home_keyboard(lang).inline_keyboard,
    ])


@router.callback_query(F.data == "free:avira:claim")
async def cb_free_avira_claim_legacy(callback: CallbackQuery, db_user, lang: str, session_factory):
    """Old 🛒 কিনুন buttons from messages sent before the link flow
    (30 Nov 18:58 card) now open the Avira card instead of dying.
    No claim is recorded, nothing is posted — same as before."""
    await cb_free_avira(callback, db_user, lang, session_factory)


@router.callback_query(F.data == "free:avira:claimed")
async def cb_free_avira_claimed(
    callback: CallbackQuery, db_user, lang: str, session_factory,
):
    """Avira claim (owner order 4 Dec 2026): the claim button IS the
    gate — tapping it records the claim, auto-posts to the Payment
    Proof group ONLY, and only then reveals the trial link. One
    claim per user, FOREVER. A repeat tap records nothing and posts
    nothing — it just shows the link again, so a user who lost the
    link can retrieve it. Auto-approve: no admin DM, no approval
    queue. The claim auto-post is best effort — a failed post never
    breaks the claim, the confirmation, or the link reveal."""
    async with session_factory() as session:
        claim = await free_items_svc.record_claim(session, db_user)
    link_text = t("free_item_avira_detail", lang)
    if claim is None:
        await answer_or_edit(
            callback,
            t("free_avira_already_claimed", lang) + "\n\n" + link_text,
            _avira_link_keyboard(lang),
        )
        return
    await answer_or_edit(
        callback,
        t("free_avira_claimed", lang) + "\n\n" + link_text,
        _avira_link_keyboard(lang),
    )
    name = db_user.first_name or db_user.username or "-"
    await group_posts_svc.post_free_item_claimed(
        callback.bot,
        claim_id=claim.id,
        item_name=t("free_item_avira", lang),
        buyer_name=name,
        buyer_telegram_id=db_user.telegram_id,
    )


@router.callback_query(F.data == "free:playpoints")
async def cb_free_playpoints(
    callback: CallbackQuery, db_user, lang: str, session_factory, state: FSMContext,
):
    """Country picker for the free Play Points account (the 6 Play Credit
    countries). Blocked EARLY — before the user types any email or
    password — when the user already used their one free attempt
    (approved before; the free-attempt guard, owner order 4 Dec 2026:
    remove/block + restart earns no second chance), or already has an
    active request."""
    async with session_factory() as session:
        if await free_claims_svc.has_used(
            session, db_user.id, free_claims_svc.FREE_ACCOUNT_ITEM_KEY
        ):
            await answer_or_edit(callback, t("free_attempt_used", lang), back_home_keyboard(lang))
            return
        if await free_acct_svc.has_active_request(session, db_user.id):
            await answer_or_edit(callback, t("free_pp_already", lang), back_home_keyboard(lang))
            return
        countries = await products_svc.list_products(session, kind="play_credit")
    if not countries:
        await answer_or_edit(callback, t("not_found", lang), back_home_keyboard(lang))
        return
    rows = [[InlineKeyboardButton(
        text=f"{free_acct_svc.country_label(p)} — "
             f"{'🆓 FREE' if free_acct_svc.is_free_country(p) else '50 BDT'}",
        callback_data=f"free:pp:country:{p.id}",
    )] for p in countries]
    rows += back_home_keyboard(lang).inline_keyboard
    await state.clear()
    await answer_or_edit(
        callback,
        _free_step_prefix(lang, "country") + "\n\n" + t("free_pp_choose_country", lang),
        InlineKeyboardMarkup(inline_keyboard=rows),
    )


@router.callback_query(F.data.startswith("free:pp:country:"))
async def cb_free_pp_country(
    callback: CallbackQuery, db_user, lang: str, session_factory, state: FSMContext,
):
    # Free-attempt guard (owner order 4 Dec 2026): a stale country
    # button must not let an already-used user into the flow — the
    # picker checks first, but this is the backstop.
    async with session_factory() as session:
        if await free_claims_svc.has_used(
            session, db_user.id, free_claims_svc.FREE_ACCOUNT_ITEM_KEY
        ):
            await answer_or_edit(callback, t("free_attempt_used", lang), back_home_keyboard(lang))
            return
    product_id = int(callback.data.split(":")[3])
    async with session_factory() as session:
        product = await session.get(Product, product_id)
        buy_product = None
        if product is not None and not free_acct_svc.is_free_country(product):
            buy_product = await free_acct_svc.find_buy_account_product(session, product)
    if product is None or not product.is_active or product.kind != "play_credit":
        await callback.answer(t("not_found", lang), show_alert=True)
        return
    if not free_acct_svc.is_free_country(product):
        # Owner order 1 Dec 2026: FREE is USA-only. Any other country
        # costs 50 BDT — offer the Buy flow for the same country
        # (buy:pkg:* is handled by the buy router, incl. the 50 BDT
        # price, quantity, payment + screenshot). No free request here.
        label = free_acct_svc.country_label(product)
        rows = []
        if buy_product is not None:
            rows.append([InlineKeyboardButton(
                text=t("free_pp_buy_button", lang),
                callback_data=f"buy:pkg:{buy_product.id}",
            )])
        else:
            rows.append([InlineKeyboardButton(
                text=t("free_pp_buy_button", lang), callback_data="menu:buy",
            )])
        rows += back_home_keyboard(lang).inline_keyboard
        await state.clear()
        await answer_or_edit(
            callback, t("free_pp_not_free", lang, country=label),
            InlineKeyboardMarkup(inline_keyboard=rows),
        )
        return
    await state.update_data(product_id=product.id, product_name=product.name)
    await state.set_state(FreeAccountStates.email)
    await answer_or_edit(
        callback,
        _free_step_prefix(lang, "email") + "\n\n" + t("free_pp_ask_email", lang),
        back_home_keyboard(lang),
    )


@router.message(FreeAccountStates.email)
async def msg_free_pp_email(message: Message, lang: str, state: FSMContext):
    email = (message.text or "").strip()
    if not _looks_like_email(email):
        await message.answer(t("free_pp_invalid_email", lang))
        return
    await state.update_data(email=email)
    await state.set_state(FreeAccountStates.password)
    await message.answer(
        _free_step_prefix(lang, "password") + "\n\n" + t("free_pp_ask_password", lang)
    )


@router.message(FreeAccountStates.password)
async def msg_free_pp_password(message: Message, lang: str, state: FSMContext):
    password = (message.text or "").strip()
    if not password:
        await message.answer(t("free_pp_ask_password", lang))
        return
    # Safety: remove the password from the chat history right away.
    try:
        await message.delete()
    except Exception:
        pass
    await state.update_data(password=password)
    # Perks (owner order 4 Dec 2026): the optional add-on is offered
    # AFTER the password and BEFORE confirm — never straight to confirm.
    await state.set_state(FreeAccountStates.perks)
    await _show_perks_offer(message, lang, state)


async def _show_perks_offer(target, lang: str, state: FSMContext) -> None:
    """Step 4/৫ — the optional Perks add-on. Back here from any later
    Perks/payment step keeps the email + password in FSM state."""
    await state.set_state(FreeAccountStates.perks)
    await state.update_data(perks_enabled=False, perks_reference=None,
                            perks_photo_file_id=None, perks_method_id=None)
    text = (
        _free_step_prefix(lang, "perks") + "\n\n"
        + t("free_pp_perks_offer", lang, fee=money_str(free_acct_svc.PERKS_FEE_BDT))
    )
    await answer_or_edit(
        target, text,
        free_perks_keyboard(lang, fee=money_str(free_acct_svc.PERKS_FEE_BDT)),
    )


async def _show_free_confirm(target, lang: str, state: FSMContext) -> None:
    """Step 5/৫ — the confirm summary. The Perks line shows whether
    the user paid the one-time fee (payment still pending verification)
    or is taking the account completely free."""
    data = await state.get_data()
    perks_on = bool(data.get("perks_enabled"))
    if perks_on:
        perks_line = t("free_pp_confirm_perks_on", lang,
                       fee=money_str(free_acct_svc.PERKS_FEE_BDT))
        perks_line += f"\n🔢 TrxID: {data.get('perks_reference', '—')}"
    else:
        perks_line = t("free_pp_confirm_perks_off", lang)
    text = (
        _free_step_prefix(lang, "confirm") + "\n\n"
        f"{t('free_pp_confirm_title', lang)}\n\n"
        f"🌍 Country: {data.get('product_name', '—')}\n"
        f"📧 Email: {data.get('email', '—')}\n"
        f"🔑 Password: ••••••\n"
        f"{perks_line}\n\n"
        f"{t('free_pp_confirm_note', lang)}"
    )
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Confirm", callback_data="free:pp:confirm"),
         InlineKeyboardButton(text="❌ Cancel", callback_data="free:pp:cancel")],
        *back_home_keyboard(lang).inline_keyboard,
    ])
    await state.set_state(FreeAccountStates.confirm)
    await answer_or_edit(target, text, reply_markup=keyboard)


@router.callback_query(F.data == "free:pp:perks:off")
async def cb_free_pp_perks_off(callback: CallbackQuery, lang: str, state: FSMContext):
    """Continue free — no Perks, straight to confirm as before."""
    await state.update_data(perks_enabled=False)
    await _show_free_confirm(callback, lang, state)


@router.callback_query(F.data == "free:pp:perks:on")
async def cb_free_pp_perks_on(
    callback: CallbackQuery, lang: str, session_factory, state: FSMContext,
):
    """Perks ON — pick a payment method for the 20 BDT one-time fee."""
    async with session_factory() as session:
        methods = await payments_svc.list_payment_methods(session)
    if not methods:
        await state.clear()
        await answer_or_edit(callback, t("not_configured", lang), back_home_keyboard(lang))
        return
    await state.set_state(FreeAccountStates.perks_method)
    text = (
        _free_step_prefix(lang, "perks") + "\n\n"
        + ("Choose a payment method:" if lang == "en" else "পেমেন্ট মাধ্যম বেছে নিন:")
    )
    await answer_or_edit(
        callback, text, free_perks_method_keyboard(lang, methods),
    )


@router.callback_query(F.data == "free:pp:perks:back")
async def cb_free_pp_perks_back(callback: CallbackQuery, lang: str, state: FSMContext):
    """Back to the Perks choice from any Perks/payment step — the email
    + password stay in FSM state, and no request is created."""
    await _show_perks_offer(callback, lang, state)


@router.callback_query(F.data.startswith("free:pp:perks:m:"))
async def cb_free_pp_perks_method(
    callback: CallbackQuery, lang: str, session_factory, state: FSMContext,
):
    """Payment method picked — show the Send Money card for the 20 BDT
    Perks fee (same theme as buy/deposit), then ask for the TrxID."""
    method_id = int(callback.data.split(":")[4])
    async with session_factory() as session:
        method = await session.get(PaymentMethod, method_id)
    if method is None:
        await callback.answer(t("not_found", lang), show_alert=True)
        return
    await state.update_data(perks_method_id=method_id)
    await state.set_state(FreeAccountStates.perks_reference)
    text = (
        _free_step_prefix(lang, "perks") + "\n\n"
        + t(
            "enter_payment_ref", lang,
            amount=money_str(free_acct_svc.PERKS_FEE_BDT),
            method=method.name,
            account=method.account_number,
        )
    )
    await answer_or_edit(callback, text, free_perks_payment_keyboard(lang))


@router.message(FreeAccountStates.perks_reference)
async def msg_free_pp_perks_reference(message: Message, lang: str, state: FSMContext, session_factory):
    """TrxID for the Perks fee — validated exactly like buy/deposit
    (8-10 letters+digits). A reused TrxID only warns; the admin
    decides at approval."""
    from app.security import validate_reference  # noqa: PLC0415
    try:
        reference = validate_reference(message.text or "")
    except ValidationError:
        await message.answer(t("free_pp_invalid_reference", lang))
        return
    async with session_factory() as session:
        if await payments_svc.reference_used(session, reference):
            await message.answer(t("duplicate_reference_warning", lang))
    await state.update_data(perks_reference=reference)
    await state.set_state(FreeAccountStates.perks_screenshot)
    text = (
        _free_step_prefix(lang, "perks") + "\n\n"
        + t("free_pp_perks_ask_screenshot", lang)
    )
    await message.answer(text, reply_markup=free_perks_payment_keyboard(lang))


@router.message(FreeAccountStates.perks_screenshot)
async def msg_free_pp_perks_screenshot(message: Message, lang: str, state: FSMContext):
    """Payment screenshot for the Perks fee. The photo's file_id is
    kept in FSM state — the file is downloaded only AFTER the request
    is created, so it lands as perks_<id>.jpg and is never orphaned."""
    photo = proofs_svc.pick_photo(message)
    if photo is None:
        await message.answer(t("invalid_screenshot", lang))
        return
    await state.update_data(perks_enabled=True, perks_photo_file_id=photo.file_id)
    await _show_free_confirm(message, lang, state)


@router.callback_query(F.data == "free:pp:confirm")
async def cb_free_pp_confirm(
    callback: CallbackQuery, db_user, lang: str, session_factory, state: FSMContext,
):
    data = await state.get_data()
    # Stale-button guard: FSM state is in-memory, so a Confirm tapped
    # after a restart must fail gracefully. With Perks ON, the TrxID
    # and the screenshot file_id must both be present.
    perks_enabled = bool(data.get("perks_enabled"))
    required = ("product_id", "email", "password")
    if perks_enabled:
        required += ("perks_reference", "perks_photo_file_id", "perks_method_id")
    if not all(k in data for k in required):
        await state.clear()
        await answer_or_edit(callback, t("session_expired", lang), back_home_keyboard(lang))
        return
    # Audit fix (4 Dec 2026): clear the state BEFORE creating the
    # request — a double-tap Confirm otherwise races past the guard
    # and creates two requests. `data` is already loaded.
    await state.clear()
    try:
        async with session_factory() as session:
            req = await free_acct_svc.create_request(
                session, db_user, int(data["product_id"]),
                data["email"], data["password"],
                perks_reference=data.get("perks_reference") if perks_enabled else None,
            )
    except (ValidationError, KeyError, ValueError) as exc:
        await state.clear()
        await answer_or_edit(callback, f"❌ {exc}", back_home_keyboard(lang))
        return
    # The request exists now — download the Perks screenshot as
    # perks_<id>.jpg. A failed download never breaks the request: the
    # admin still sees the TrxID and can ask the user to resend it.
    proof_name = None
    proof_failed = False
    if perks_enabled:
        try:
            dest = proofs_svc.proof_dir() / proofs_svc.proof_filename("perks", req.id)
            await callback.bot.download(data["perks_photo_file_id"], destination=dest)
            proof_name = dest.name
        except Exception:
            proof_name = None
            proof_failed = True
        if proof_name:
            async with session_factory() as session:
                fresh = await free_acct_svc.get_request(session, req.id)
                if fresh is not None:
                    fresh.perks_proof_path = proof_name
                    await session.commit()
    await state.clear()
    await answer_or_edit(callback, t("free_pp_created", lang), back_home_keyboard(lang))
    name = db_user.first_name or db_user.username or "-"
    if perks_enabled:
        perks_line = (
            f"🎁 Perks: ✅ ON — {money_str(free_acct_svc.PERKS_FEE_BDT)} BDT "
            f"(⏳ payment pending verification)\n"
            f"🔢 Perks TrxID: {data.get('perks_reference', '—')}\n"
        )
    else:
        perks_line = "🎁 Perks: ❌ OFF — Free\n"
    admin_text = (
        f"🎮 New free Play Points account request FA-{req.id}\n"
        f"👤 {name} (@{db_user.username or '-'})\n"
        f"🆔 {db_user.telegram_id}\n"
        f"🌍 Country: {data.get('product_name', '—')}\n"
        f"📧 Email: {req.email}\n"
        # Audit fix (4 Dec 2026): the raw password was shown here
        # while the dashboard shows the cleaned one — a user-typed
        # "Password:" label got pasted into Google login. Use the
        # same display_password() as the dashboard.
        f"🔑 Password: {free_acct_svc.display_password(req.password)}\n"
        f"{perks_line}"
    )
    if perks_enabled and proof_name:
        admin_text += "📷 Perks payment screenshot attached."
        await notify_admins_with_photo(
            callback.bot, proofs_svc.proof_dir() / proof_name, admin_text,
            reply_markup=admin_request_keyboard("fa", req.id),
            session_factory=session_factory,
        )
    else:
        if proof_failed:
            # Audit fix (4 Dec 2026): a failed download used to be
            # invisible — the admin saw a TrxID with no screenshot
            # and no hint one was supposed to arrive.
            admin_text += ("⚠️ Perks payment screenshot FAILED to download — "
                           "ask the user to resend it.")
        await notify_admins(
            callback.bot, admin_text, session_factory=session_factory,
            reply_markup=admin_request_keyboard("fa", req.id),
        )


@router.callback_query(F.data == "free:pp:cancel")
async def cb_free_pp_cancel(callback: CallbackQuery, lang: str, state: FSMContext):
    await state.clear()
    await answer_or_edit(
        callback, t("free_pp_cancelled", lang), free_items_keyboard(lang),
    )


@router.callback_query(F.data.startswith("free:pp:send_code:"))
async def cb_free_pp_send_code(
    callback: CallbackQuery, db_user, lang: str, session_factory, state: FSMContext,
):
    """User taps 'Send code' after the admin asked for a login code —
    the next text they send is saved as the code for this request."""
    req_id = int(callback.data.split(":")[3])
    async with session_factory() as session:
        req = await free_acct_svc.get_request(session, req_id)
    if req is None or req.user_id != db_user.id or req.status != "pending" or req.code_requested_at is None:
        await callback.answer(t("not_found", lang), show_alert=True)
        return
    await state.update_data(code_req_id=req.id)
    await state.set_state(FreeAccountStates.waiting_code)
    await answer_or_edit(callback, t("free_code_ask_code", lang), back_home_keyboard(lang))


@router.message(
    StateFilter(None, FreeAccountStates.waiting_code),
    F.text.regexp(r"^\d{6}$"),
)
async def msg_free_pp_code_auto(
    message: Message, db_user, lang: str, session_factory, state: FSMContext,
):
    """Smart batch 3 #28: a 6-digit message from a user with a pending
    code request IS the code — no button tap needed. The user just
    types the code and the bot catches it. Only matches when the user
    is idle or already waiting for a code, so a 6-digit quantity in a
    buy/sell flow is never swallowed."""
    code = (message.text or "").strip()
    async with session_factory() as session:
        req = await free_acct_svc.get_pending_code_request(session, db_user.id)
    if req is None:
        return
    await _submit_code(message, req.id, code, lang, state, session_factory)


async def _submit_code(message: Message, req_id: int, code: str, lang: str,
                       state: FSMContext, session_factory) -> None:
    """Save a typed login code, delete it from the chat (like the
    password) and forward it to the admins."""
    try:
        async with session_factory() as session:
            req = await free_acct_svc.submit_code(session, req_id, code)
            from app.models import User as _User
            user = await session.get(_User, req.user_id)
    except (ValidationError, ValueError) as exc:
        await state.clear()
        await message.answer(f"❌ {exc}")
        return
    await state.clear()
    # Safety: remove the code from the chat history right away.
    try:
        await message.delete()
    except Exception:
        pass
    await message.answer(t("free_code_sent", lang))
    type_label = t(f"free_code_type_{req.code_type or 'otp'}", "en")
    await notify_admins(
        message.bot,
        t("free_code_received_admin", "en", req_id=req.id,
          username=(user.username or "-") if user else "-",
          telegram_id=user.telegram_id if user else "-",
          type_label=type_label, code=code),
        reply_markup=admin_request_keyboard("fa", req.id),
        session_factory=session_factory,
    )


@router.message(FreeAccountStates.waiting_code)
async def msg_free_pp_code(message: Message, lang: str, session_factory, state: FSMContext):
    """Save the login code the user typed, delete it from the chat
    (like the password), and forward it to the admins."""
    code = (message.text or "").strip()
    data = await state.get_data()
    req_id = data.get("code_req_id")
    if not code or not req_id:
        await message.answer(t("free_code_ask_code", lang))
        return
    await _submit_code(message, int(req_id), code, lang, state, session_factory)


@router.callback_query(F.data.startswith("free:pp:new_password:"))
async def cb_free_pp_new_password(
    callback: CallbackQuery, db_user, lang: str, session_factory, state: FSMContext,
):
    """User taps 'Send new password' after the admin marked the old one
    incorrect — the next text they send replaces the saved password."""
    req_id = int(callback.data.split(":")[3])
    async with session_factory() as session:
        req = await free_acct_svc.get_request(session, req_id)
    if req is None or req.user_id != db_user.id or req.status != "pending":
        await callback.answer(t("not_found", lang), show_alert=True)
        return
    await state.update_data(new_password_req_id=req.id)
    await state.set_state(FreeAccountStates.new_password)
    await answer_or_edit(callback, t("free_new_password_ask", lang), back_home_keyboard(lang))


@router.message(FreeAccountStates.new_password)
async def msg_free_pp_new_password(message: Message, lang: str, session_factory, state: FSMContext):
    """Save the NEW password (after the user reset it), delete it from
    the chat (like the first password), and tell the admins to retry."""
    password = (message.text or "").strip()
    data = await state.get_data()
    req_id = data.get("new_password_req_id")
    if not password or not req_id:
        await message.answer(t("free_new_password_ask", lang))
        return
    try:
        async with session_factory() as session:
            req = await free_acct_svc.update_password(session, int(req_id), password)
            user = await session.get(User, req.user_id)
    except (ValidationError, ValueError) as exc:
        await state.clear()
        await message.answer(f"❌ {exc}")
        return
    await state.clear()
    # Safety: remove the password from the chat history right away.
    try:
        await message.delete()
    except Exception:
        pass
    await message.answer(t("free_new_password_saved", lang))
    await notify_admins(
        message.bot,
        t("free_password_received_admin", "en", req_id=req.id,
          username=(user.username or "-") if user else "-",
          telegram_id=user.telegram_id if user else "-",
          password=password),
        reply_markup=admin_request_keyboard("fa", req.id),
        session_factory=session_factory,
    )
