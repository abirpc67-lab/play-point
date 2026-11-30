# PLAY POINT — Telegram Marketplace Bot

A bilingual (Bangla + English) Telegram marketplace bot for buying and
selling **Play Points**, with a full web admin dashboard — built for the
owner's Windows PC, running on **localhost only**.

- **Bot:** [@playpointbd_official_bot](https://t.me/playpointbd_official_bot)
- **Dashboard:** http://127.0.0.1:8000 (after starting)
- **Cost:** ৳0 — free only. **Production: INACTIVE (test mode).**

---

## What it does

**For customers (Telegram bot):**
- Welcome screen, automatic registration, Bangla/English language switch
- Premium dashboard with all 14 menu items — Buy, Sell, Quick Sell, Wallet,
  Payment Methods, My Orders, My Activity, Transaction History, Receipt,
  Order Cancellation, Announcements, Help & Support, Language Settings,
  My Profile
- **Buy** Play Points: packages or custom quantity, configurable prices,
  order ID `PP-YYYYMMDD-XXXXXX`, payment reference, admin verification
- **Sell** Play Credit + GPC at configured rates with an estimated payout
- **Quick Sell** with duplicate-submission protection
- **Wallet** with an immutable ledger (Decimal money, never float),
  deposits/withdrawals approved by an admin, refunds as reversing entries,
  PDF receipts
- Referrals, coupons, support tickets, announcements, notifications

**For admins:**
- Telegram `/admin` panel **and** a web dashboard with all 22 modules:
  Overview, Users, Orders, Buy/Sell/Quick Sell orders, Wallet, Deposits,
  Withdrawals, Payment Methods, Products, Pricing, Transactions,
  Cancellations, Announcements, Support, Reports & Analytics, Roles,
  Notifications, System Settings, Security Logs, Database Backup
- 5 roles with RBAC on every admin action: `super_admin`, `admin`,
  `order_manager`, `finance_manager`, `support_manager` — plus audit logs
- Maintenance mode, CSV/Excel reports, daily/monthly reports, health
  monitoring, backup/restore
- **All dashboard numbers come from the real database — never fake statistics.**

**Money rules (enforced in code, tested):**
- Deposits credit the wallet **only** when an admin approves them.
- Withdrawals debit the wallet **only** at approval time.
- Sell payouts sit in a pending balance until approved, then move to the
  available balance exactly once; rejection releases the hold.
- Refunds are reversing ledger entries — the original entry is never edited,
  and one refund per transaction is enforced.
- Manual adjustments require a reason. The ledger is immutable
  (a database trigger blocks UPDATE/DELETE).

**Payment verification is manual, by an admin, only.** There is no automatic
payment verification and no unofficial payment API anywhere in this project.

---

## Tech stack

Python 3.12 · aiogram 3.x · SQLAlchemy 2.x · Alembic · FastAPI · Jinja2 ·
fpdf2 · PostgreSQL (production target) / SQLite (dev fallback) · pytest

## Project structure

```
play-point/
├── main.py                  # Starts the bot + dashboard together
├── app/
│   ├── config.py            # .env settings (token is never logged)
│   ├── database.py          # Async engine, init_db (incl. ledger trigger)
│   ├── models.py            # 28 tables
│   ├── i18n.py              # Bangla + English strings
│   ├── security.py          # Validation, rate limiting, secrets masking
│   ├── utils.py             # Decimal money, ID generators, validators
│   ├── services/            # Business logic: users, wallet, orders,
│   │                        # products, payments, admin, receipts, reports
│   ├── bot/                 # aiogram: keyboards, middleware, handlers
│   └── web/                 # FastAPI admin dashboard + templates
├── alembic/                 # Migrations (0001–0003)
├── scripts/                 # init_db.py, keep_alive.sh
├── tests/                   # pytest suite (mocked Telegram, temp DB)
├── docs/                    # DEPLOYMENT.md, PRODUCTION_CHECKLIST.md
├── START_PLAY_POINT.bat     # Windows: start
├── STOP_PLAY_POINT.bat      # Windows: stop
├── CHECK_PLAY_POINT.bat     # Windows: health check
├── BACKUP_PLAY_POINT.bat    # Windows: backup
├── requirements.txt
└── .env.example             # BOT_TOKEN placeholder only — no real token
```

## Quick start (Windows PC)

1. Copy this folder to `C:\PLAY_POINT\`.
2. Double-click `START_PLAY_POINT.bat` (installs Python deps on first run).
3. Paste the bot token from @BotFather into `.env` (`BOT_TOKEN=...`).
4. Run `START_PLAY_POINT.bat` again.
5. Open the dashboard at http://127.0.0.1:8000 and the bot at
   https://t.me/playpointbd_official_bot.

Full steps, PostgreSQL setup, troubleshooting and the localhost limitation
(PC must stay on and online) are in [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md).

## Tests

```bash
pytest -v
```

Tests run against a throwaway in-memory SQLite database with mocked Telegram
objects — no real token, no real money, no live Telegram calls. They cover
the user journey, wallet safety (double-spend / double-refund / double-confirm
refused), admin permissions, DB constraints and error recovery.

## Important notes

- **Never put a real bot token in a file, chat or Git.** The owner pastes the
  token from @BotFather into `.env` himself.
- **Production is INACTIVE.** See [`docs/PRODUCTION_CHECKLIST.md`](docs/PRODUCTION_CHECKLIST.md)
  — activation needs the owner's manual approval.
- **Localhost limitation:** the bot only answers while the PC is on, the
  program is running, and the internet is connected.
