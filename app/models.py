"""PLAY POINT — database models (SQLAlchemy 2.x, async).

Money is ALWAYS ``Numeric(19, 4)`` mapped to ``Decimal`` — never float.
No prices, products, users or balances are ever seeded: a NULL price means
"not set yet yet" and the bot shows "not configured yet" screens by design.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.utils import utcnow


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


# ---------------------------------------------------------------- users
class User(Base, TimestampMixin):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    telegram_id: Mapped[int] = mapped_column(Integer, unique=True, nullable=False)
    username: Mapped[str | None] = mapped_column(String(64))
    first_name: Mapped[str | None] = mapped_column(String(128))
    language: Mapped[str] = mapped_column(String(2), default="en", nullable=False)
    language_set: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # True once the user explicitly picked a language (post-join picker or
    # Language Settings). False = still on the "en" default, show the picker
    # right after a successful join Verify.
    buy_guide_seen: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # Guided buy (owner order 2 Dec 2026): True once the user has seen
    # the first-time "how to buy" guide — it shows only on their first Buy.
    status: Mapped[str] = mapped_column(String(16), default="active", nullable=False)
    # active | suspended
    join_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # True once the user passed the force-join group check.
    stars: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # Smart batch 4 #47 — admin star rating, 0-5. 0 = not rated.
    birthday: Mapped[date | None] = mapped_column(Date)
    # Smart batch 4 #50 — admin sets it on the user profile; the bot
    # sends a birthday wish on the day. None = unknown.
    referrer_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    referrer: Mapped["User | None"] = relationship("User", remote_side=[id])
    wallet: Mapped["Wallet | None"] = relationship(
        "Wallet", back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    orders: Mapped[list["Order"]] = relationship("Order", back_populates="user")

    def is_suspended(self) -> bool:
        return self.status == "suspended"


# ---------------------------------------------------------------- roles
class Role(Base):
    __tablename__ = "roles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)


class Permission(Base):
    __tablename__ = "permissions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)


class RolePermission(Base):
    __tablename__ = "role_permissions"

    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id"), primary_key=True)
    permission_id: Mapped[int] = mapped_column(
        ForeignKey("permissions.id"), primary_key=True
    )


class Admin(Base, TimestampMixin):
    __tablename__ = "admins"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"), unique=True, nullable=False
    )
    added_by: Mapped[int | None] = mapped_column(Integer)

    user: Mapped["User"] = relationship("User")
    roles: Mapped[list["AdminRole"]] = relationship(
        "AdminRole", back_populates="admin", cascade="all, delete-orphan"
    )


class AdminRole(Base):
    __tablename__ = "admin_roles"

    admin_id: Mapped[int] = mapped_column(ForeignKey("admins.id"), primary_key=True)
    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id"), primary_key=True)

    admin: Mapped["Admin"] = relationship("Admin", back_populates="roles")
    role: Mapped["Role"] = relationship("Role")


# Standard roles / permissions (created by scripts/init_db.py, not seeded data).
ROLE_NAMES = ["super_admin", "admin", "order_manager", "finance_manager", "support_manager"]

PERMISSIONS = [
    "users.view", "users.suspend",
    "orders.view", "orders.approve", "orders.reject",
    "products.manage", "pricing.manage",
    "finance.view", "finance.approve", "finance.adjust", "finance.refund",
    "payments.manage",
    "reports.view", "reports.export",
    "system.manage", "roles.manage",
    "support.answer", "announcements.manage",
]

# role -> permission codes
ROLE_PERMISSIONS: dict[str, list[str]] = {
    "super_admin": PERMISSIONS,
    "admin": [p for p in PERMISSIONS if p != "roles.manage"],
    "order_manager": ["orders.view", "orders.approve", "orders.reject", "users.view", "support.answer"],
    "finance_manager": ["finance.view", "finance.approve", "finance.adjust", "finance.refund", "orders.view", "reports.view"],
    "support_manager": ["users.view", "support.answer", "orders.view", "announcements.manage"],
}


# ---------------------------------------------------------------- catalogue
class Category(Base, TimestampMixin):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), default="buy", nullable=False)
    # buy | sell
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class Product(Base, TimestampMixin):
    __tablename__ = "products"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id"))
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(16), default="buy", nullable=False)
    # buy | play_credit | gpc
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    category: Mapped["Category | None"] = relationship("Category")
    prices: Mapped[list["ProductPrice"]] = relationship(
        "ProductPrice", back_populates="product", cascade="all, delete-orphan"
    )


class ProductPrice(Base, TimestampMixin):
    __tablename__ = "product_prices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), nullable=False)
    min_qty: Mapped[Decimal] = mapped_column(
        Numeric(19, 4), default=Decimal("1"), nullable=False
    )
    max_qty: Mapped[Decimal] = mapped_column(
        Numeric(19, 4), default=Decimal("1000"), nullable=False
    )
    # NULL = not set yet (admin must configure; bot shows "not configured").
    buy_price: Mapped[Decimal | None] = mapped_column(Numeric(19, 4))
    sell_rate: Mapped[Decimal | None] = mapped_column(Numeric(19, 4))
    currency: Mapped[str] = mapped_column(String(8), default="BDT", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    product: Mapped["Product"] = relationship("Product", back_populates="prices")


class PriceChangeLog(Base, TimestampMixin):
    """Smart batch 4 #38 — price history. One row per price change
    (buy and/or sell), written by products.set_price, so the admin can
    see WHO changed WHICH price and WHEN. The upsert in set_price edits
    the live row in place, so without this log the old price was lost."""

    __tablename__ = "price_change_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), nullable=False)
    changed_by: Mapped[int | None] = mapped_column(Integer)
    # Admin Telegram ID that made the change (None = unknown / script).
    old_buy_price: Mapped[Decimal | None] = mapped_column(Numeric(19, 4))
    new_buy_price: Mapped[Decimal | None] = mapped_column(Numeric(19, 4))
    old_sell_rate: Mapped[Decimal | None] = mapped_column(Numeric(19, 4))
    new_sell_rate: Mapped[Decimal | None] = mapped_column(Numeric(19, 4))


# ---------------------------------------------------------------- free VPN stock
class FreeVpnStock(Base, TimestampMixin):
    """One row = one Avira Phantom VPN account the admin stocked for the
    Free Items giveaway. ``account`` holds the credential line as the admin
    pasted it (e.g. ``email:password`` or a code) and is handed to exactly
    one user when claimed. Owner order 30 Nov 18:54: stock system, bot
    auto-delivers; mirrors @goriberbondhu_shop_bot's free Avira offer."""

    __tablename__ = "free_vpn_stock"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    item_key: Mapped[str] = mapped_column(String(64), default="avira_phantom_vpn", nullable=False)
    # avira_phantom_vpn (only item for now; keyed so more free items can reuse it)
    account: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="available", nullable=False)
    # available | claimed
    claimed_by_telegram_id: Mapped[int | None] = mapped_column(Integer)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FreeItemClaim(Base, TimestampMixin):
    """One row = one user claimed a free item (Avira, owner order
    4 Dec 2026). Avira is auto-approved — no admin step — so the
    claim itself is the record and the Payment Proof group post is
    the proof. One claim per user per item, FOREVER: the unique
    constraint on (user_id, item_key) enforces one Avira ever, not
    one per day. A second tap shows "already claimed" and posts
    nothing.

    LEGACY (owner order 4 Dec 2026, free-attempt guard): superseded
    by FreeClaim below — the uniform free-claim record for ALL free
    offers (Avira + free Play Points account + future ones). This
    table is kept so old rows stay readable; ensure_free_claims()
    copies every row here into free_claims on startup, so no
    lifetime claim is ever lost. New claims go to FreeClaim only."""

    __tablename__ = "free_item_claims"
    __table_args__ = (
        UniqueConstraint("user_id", "item_key", name="uq_free_item_claim_user_item"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    item_key: Mapped[str] = mapped_column(String(64), default="avira", nullable=False)
    # avira (only item for now; keyed so more free items can reuse it)


class FreeClaim(Base, TimestampMixin):
    """Uniform free-claim record (owner order 4 Dec 2026, free-attempt
    guard): ONE row = one user used one free offer, FOREVER.

    One free attempt per user per offer — a user who removes/blocks
    the bot and restarts with a fresh /start gets NO second chance:
    the Telegram user ID is stable across block/restart, the user row
    survives (UserMiddleware get-or-creates by telegram_id), and this
    row survives with it. item_key is "free_account" (free USA Play
    Points account, marked when the request is APPROVED — a rejected
    request is NOT a used attempt, so the wrong-password retry stays
    open) or "avira" (marked on the claim tap, auto-approved) — future
    free offers reuse the same table with their own key. The unique
    constraint is the backstop, so a double-tap / double-submit race
    can never create a second row."""

    __tablename__ = "free_claims"
    __table_args__ = (
        UniqueConstraint("user_id", "item_key", name="uq_free_claim_user_item"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    item_key: Mapped[str] = mapped_column(String(64), nullable=False)
    # free_account | avira | (future free offers)


class PaymentMethod(Base, TimestampMixin):
    __tablename__ = "payment_methods"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    # bKash | Nagad | Rocket | Bank Transfer | Other
    account_name: Mapped[str | None] = mapped_column(String(128))
    account_number: Mapped[str | None] = mapped_column(String(64))
    instructions: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


# ---------------------------------------------------------------- wallet
class Wallet(Base, TimestampMixin):
    __tablename__ = "wallets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"), unique=True, nullable=False
    )
    available_balance: Mapped[Decimal] = mapped_column(
        Numeric(19, 4), default=Decimal("0"), nullable=False
    )
    pending_balance: Mapped[Decimal] = mapped_column(
        Numeric(19, 4), default=Decimal("0"), nullable=False
    )

    user: Mapped["User"] = relationship("User", back_populates="wallet")
    ledger: Mapped[list["WalletLedger"]] = relationship(
        "WalletLedger", back_populates="wallet", cascade="all, delete-orphan"
    )


class WalletLedger(Base):
    """Immutable ledger. Rows are NEVER updated or deleted — enforced by
    the app layer and by the 0003 migration trigger."""

    __tablename__ = "wallet_ledger"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    wallet_id: Mapped[int] = mapped_column(ForeignKey("wallets.id"), nullable=False)
    transaction_id: Mapped[str] = mapped_column(
        String(64), unique=True, nullable=False
    )
    entry_type: Mapped[str] = mapped_column(String(8), nullable=False)  # credit|debit
    amount: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    balance_after: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    # deposit | withdrawal | order_payment | sell_credit | refund | adjustment | manual
    reference_type: Mapped[str | None] = mapped_column(String(32))
    reference_id: Mapped[int | None] = mapped_column(Integer)
    reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    wallet: Mapped["Wallet"] = relationship("Wallet", back_populates="ledger")


# ---------------------------------------------------------------- orders
ORDER_STATUSES = [
    "pending", "under_review", "approved", "processing",
    "completed", "rejected", "cancellation_requested", "cancelled",
]


class Order(Base, TimestampMixin):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_number: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    # buy | sell | quick_sell
    category: Mapped[str | None] = mapped_column(String(16))
    # play_credit | gpc (sell side)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id"))
    quantity: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    unit_price: Mapped[Decimal | None] = mapped_column(Numeric(19, 4))
    total_amount: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    payout_amount: Mapped[Decimal | None] = mapped_column(Numeric(19, 4))
    status: Mapped[str] = mapped_column(String(24), default="pending", nullable=False)
    payment_method_id: Mapped[int | None] = mapped_column(
        ForeignKey("payment_methods.id")
    )
    payment_reference: Mapped[str | None] = mapped_column(String(128))
    payment_proof_path: Mapped[str | None] = mapped_column(String(512))
    # Filename of the payment screenshot in the proofs dir, e.g.
    # "order_12.jpg" (owner order 30 Nov 22:28 — screenshot is mandatory
    # for buy orders; NULL for sell orders and pre-screenshot orders).
    buyer_email: Mapped[str | None] = mapped_column(String(320))
    # Guided buy (owner order 2 Dec 2026): the Google email the buyer
    # wants the Play Points account delivered to. Asked only for the
    # Play Points Accounts category; NULL for other buys.
    buyer_password: Mapped[str | None] = mapped_column(String(320))
    # Urgent fix (owner order 3 Dec 2026, ~21:12): the buy flow asked
    # for the email only, so the admin could never log in to enable
    # Play Points. Asked right after the email, only for Play Points
    # Accounts. Stored plaintext BY DESIGN (the admin needs it to log
    # in) and shown only to admins; the chat message is deleted at once.
    admin_note: Mapped[str | None] = mapped_column(Text)
    coupon_code: Mapped[str | None] = mapped_column(String(32))

    user: Mapped["User"] = relationship("User", back_populates="orders")
    product: Mapped["Product | None"] = relationship("Product")
    items: Mapped[list["OrderItem"]] = relationship(
        "OrderItem", back_populates="order", cascade="all, delete-orphan"
    )
    history: Mapped[list["OrderStatusHistory"]] = relationship(
        "OrderStatusHistory", back_populates="order", cascade="all, delete-orphan"
    )

    __table_args__ = (Index("ix_orders_user_status", "user_id", "status"),)


class OrderItem(Base):
    __tablename__ = "order_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), nullable=False)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id"))
    quantity: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    unit_price: Mapped[Decimal | None] = mapped_column(Numeric(19, 4))
    total: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)

    order: Mapped["Order"] = relationship("Order", back_populates="items")


class OrderStatusHistory(Base):
    __tablename__ = "order_status_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), nullable=False)
    old_status: Mapped[str | None] = mapped_column(String(24))
    new_status: Mapped[str] = mapped_column(String(24), nullable=False)
    changed_by: Mapped[int | None] = mapped_column(Integer)  # telegram id
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    order: Mapped["Order"] = relationship("Order", back_populates="history")


class Transaction(Base, TimestampMixin):
    __tablename__ = "transactions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    transaction_id: Mapped[str] = mapped_column(
        String(64), unique=True, nullable=False
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), default="pending", nullable=False
    )  # pending | completed | rejected
    order_id: Mapped[int | None] = mapped_column(ForeignKey("orders.id"))
    wallet_ledger_id: Mapped[int | None] = mapped_column(
        ForeignKey("wallet_ledger.id")
    )

    user: Mapped["User"] = relationship("User")


# ---------------------------------------------------------------- money in/out
class DepositRequest(Base, TimestampMixin):
    __tablename__ = "deposit_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    payment_method_id: Mapped[int] = mapped_column(
        ForeignKey("payment_methods.id"), nullable=False
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    payment_reference: Mapped[str | None] = mapped_column(String(128))
    payment_proof_path: Mapped[str | None] = mapped_column(String(512))
    # Filename of the payment screenshot in the proofs dir, e.g.
    # "deposit_7.jpg" (owner order 30 Nov 22:28 — screenshot is mandatory
    # for deposits; NULL for pre-screenshot requests).
    status: Mapped[str] = mapped_column(
        String(16), default="pending", nullable=False
    )  # pending | approved | rejected
    reviewed_by: Mapped[int | None] = mapped_column(Integer)
    review_note: Mapped[str | None] = mapped_column(Text)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped["User"] = relationship("User")
    payment_method: Mapped["PaymentMethod"] = relationship("PaymentMethod")


class WithdrawalRequest(Base, TimestampMixin):
    __tablename__ = "withdrawal_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    payment_method_id: Mapped[int] = mapped_column(
        ForeignKey("payment_methods.id"), nullable=False
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    account_number: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(
        String(16), default="pending", nullable=False
    )  # pending | approved | rejected
    reviewed_by: Mapped[int | None] = mapped_column(Integer)
    review_note: Mapped[str | None] = mapped_column(Text)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped["User"] = relationship("User")
    payment_method: Mapped["PaymentMethod"] = relationship("PaymentMethod")


class UserPayoutAccount(Base, TimestampMixin):
    """One-time wallet setup (owner order 1 Dec 2026).

    The user saves their payout number ONCE per payment method (bKash /
    Nagad) in the Wallet menu. At withdrawal time the bot uses the saved
    number — the user does not type it again. One row per (user, method).
    The admin sees the saved numbers on the user profile (they need them
    to send the money).
    """

    __tablename__ = "user_payout_accounts"
    __table_args__ = (
        UniqueConstraint("user_id", "payment_method_id", name="uq_payout_user_method"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    payment_method_id: Mapped[int] = mapped_column(
        ForeignKey("payment_methods.id"), nullable=False
    )
    account_number: Mapped[str] = mapped_column(String(64), nullable=False)

    user: Mapped["User"] = relationship("User")
    payment_method: Mapped["PaymentMethod"] = relationship("PaymentMethod")


class FreeAccountRequest(Base, TimestampMixin):
    """Free Play Points account request (owner order 1 Dec 2026).

    The user picks a country (one of the 6 active Play Credit countries)
    and gives a Google email + password. The bot NEVER logs in itself —
    the owner takes the credentials from the dashboard / admin DM, logs
    in on his own phone, enables Play Points, then approves here.

    One free account per user (owner order, "must be"): the partial
    unique index below blocks a second request while a pending or
    approved one exists. A rejected request may be retried — no free
    account was delivered, so the one-free rule is not broken.

    The password is stored in plaintext BY DESIGN — the owner needs it
    to log in — and is shown only to admins (dashboard detail page and
    the admin DM). Anyone with dashboard admin access can see it.
    """
    __tablename__ = "free_account_requests"
    __table_args__ = (
        Index(
            "uq_free_account_active_user", "user_id", unique=True,
            sqlite_where=text("status IN ('pending', 'approved')"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id"))
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    password: Mapped[str] = mapped_column(String(512), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), default="pending", nullable=False
    )  # pending | approved | rejected
    reviewed_by: Mapped[int | None] = mapped_column(Integer)
    review_note: Mapped[str | None] = mapped_column(Text)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Professional code flow (owner order 1 Dec 2026): Google login
    # sometimes asks for a code — the admin requests WHATEVER code is
    # needed from the dashboard (6-digit code / phone Approve / backup
    # code / other + a note), the bot asks the user, and the user's
    # reply lands in the admin DM + dashboard. The admin logs in on
    # his own phone, logs out, marks it here, and only then approves.
    code_type: Mapped[str | None] = mapped_column(String(32))
    code_note: Mapped[str | None] = mapped_column(String(512))
    code_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    code_value: Mapped[str | None] = mapped_column(String(512))
    code_received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    logged_out: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    logged_out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Wrong-password flow (owner order 1 Dec 2026): one wrong password
    # costs nothing — the admin marks it, the bot auto-replies asking
    # the user to reset (Forgot password) and send the NEW password.
    password_incorrect: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    password_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    password_incorrect_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Play Points Perks (owner order 4 Dec 2026): optional add-on, 20 BDT
    # one-time. The user picks it BEFORE confirm in the free flow, pays
    # by TrxID + screenshot, and the admin verifies that payment at the
    # same approval step as the account (approve -> perks approved,
    # reject -> perks rejected). perks_status: none | pending |
    # approved | rejected. The proof photo is stored as perks_<id>.jpg.
    perks_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    perks_fee_bdt: Mapped[Decimal | None] = mapped_column(Numeric(19, 4))
    perks_reference: Mapped[str | None] = mapped_column(String(128))
    perks_proof_path: Mapped[str | None] = mapped_column(String(512))
    perks_status: Mapped[str] = mapped_column(String(16), default="none", nullable=False)

    user: Mapped["User"] = relationship("User")
    product: Mapped["Product"] = relationship("Product")


class PaymentSubmission(Base, TimestampMixin):
    __tablename__ = "payment_submissions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    order_id: Mapped[int | None] = mapped_column(ForeignKey("orders.id"))
    deposit_request_id: Mapped[int | None] = mapped_column(
        ForeignKey("deposit_requests.id")
    )
    payment_method_id: Mapped[int] = mapped_column(
        ForeignKey("payment_methods.id"), nullable=False
    )
    reference: Mapped[str | None] = mapped_column(String(128))
    proof_note: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        String(16), default="pending", nullable=False
    )  # pending | under_review | approved | rejected

    user: Mapped["User"] = relationship("User")


class CancellationRequest(Base, TimestampMixin):
    __tablename__ = "cancellation_requests"
    __table_args__ = (UniqueConstraint("order_id", name="uq_cancel_one_per_order"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id"), unique=True, nullable=False
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), default="pending", nullable=False
    )  # pending | approved | rejected
    reviewed_by: Mapped[int | None] = mapped_column(Integer)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    order: Mapped["Order"] = relationship("Order")


class Receipt(Base):
    __tablename__ = "receipts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    receipt_number: Mapped[str] = mapped_column(
        String(32), unique=True, nullable=False
    )
    transaction_id: Mapped[str] = mapped_column(String(64), nullable=False)
    order_id: Mapped[int | None] = mapped_column(ForeignKey("orders.id"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    payment_method: Mapped[str | None] = mapped_column(String(64))
    issued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    pdf_path: Mapped[str | None] = mapped_column(String(256))


# ---------------------------------------------------------------- extras
class Referral(Base, TimestampMixin):
    __tablename__ = "referrals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    referrer_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    referred_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"), unique=True, nullable=False
    )
    reward_amount: Mapped[Decimal | None] = mapped_column(Numeric(19, 4))
    status: Mapped[str] = mapped_column(
        String(16), default="pending", nullable=False
    )  # pending | rewarded


class Coupon(Base, TimestampMixin):
    __tablename__ = "coupons"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    discount_type: Mapped[str] = mapped_column(String(16), nullable=False)
    # percent | fixed
    discount_value: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    max_uses: Mapped[int | None] = mapped_column(Integer)
    used_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    valid_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class SupportTicket(Base, TimestampMixin):
    __tablename__ = "support_tickets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    subject: Mapped[str] = mapped_column(String(128), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), default="open", nullable=False
    )  # open | answered | closed
    admin_reply: Mapped[str | None] = mapped_column(Text)

    user: Mapped["User"] = relationship("User")


class UserMessage(Base, TimestampMixin):
    """A private DM between a user and the bot, saved for the live
    website inbox (owner order 1 Dec 2026: user messages must be
    visible LIVE on the dashboard, full history).

    Only private chats are logged — group messages never land here.
    ``direction`` is 'in' (user -> bot) or 'out' (bot -> user).
    ``kind`` is what the row actually is: 'user' (a typed message),
    'tap' (a button tap — "👆 Tapped: …"), or 'bot' (a bot reply).
    v1 recorded incoming messages only; since 1 Dec 20:37 the live
    session view also records taps and bot replies, so the dashboard
    reads like watching the user use the bot. ``is_read`` flips when an
    admin opens the conversation, so the inbox can show unread counts.
    """
    __tablename__ = "user_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    telegram_id: Mapped[int] = mapped_column(Integer, nullable=False)
    direction: Mapped[str] = mapped_column(String(8), default="in", nullable=False)
    kind: Mapped[str] = mapped_column(String(8), default="user", nullable=False)
    text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    user: Mapped["User"] = relationship("User")

    __table_args__ = (
        Index("ix_user_messages_user_created", "user_id", "created_at"),
    )


class Announcement(Base, TimestampMixin):
    __tablename__ = "announcements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(128), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by: Mapped[int | None] = mapped_column(Integer)
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Smart batch 4 #49 — when set, the announcement stays hidden
    # (is_active False) until the scheduler posts it at this time.
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Set when the scheduler posted it to the Main group.


class BroadcastLog(Base, TimestampMixin):
    __tablename__ = "broadcast_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    text_en: Mapped[str] = mapped_column(Text, nullable=False)
    text_bn: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="sending", nullable=False)
    # sending | done
    total_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sent_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_by: Mapped[int | None] = mapped_column(Integer)


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    title: Mapped[str] = mapped_column(String(128), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class ActivityLog(Base):
    __tablename__ = "activity_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    details: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class SystemSetting(Base):
    __tablename__ = "system_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class ReadyMessage(Base, TimestampMixin):
    """Ready-made messages the admin sends users from the dashboard
    (owner order 1 Dec 2026 — 'ready message dashboard-e rakho onk
    golo': login steps, wrong password, code asks...). Bilingual text;
    ``key`` is the stable slug the seeder uses so re-seeding never
    duplicates a message the admin edited."""

    __tablename__ = "ready_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    category: Mapped[str] = mapped_column(String(64), default="General", nullable=False)
    title: Mapped[str] = mapped_column(String(128), nullable=False)
    text_en: Mapped[str] = mapped_column(Text, nullable=False)
    text_bn: Mapped[str] = mapped_column(Text, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
