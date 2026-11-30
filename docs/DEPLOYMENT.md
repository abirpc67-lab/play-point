# PLAY POINT — Deployment Guide

> **Target:** the owner's Windows PC, `C:\PLAY_POINT\`, localhost only.
> **Cost:** ৳0 — free only. Nothing in this guide buys anything.
> **Production status:** INACTIVE (test mode only). Public deployment needs the
> owner's manual approval first — see `docs/PRODUCTION_CHECKLIST.md`.

---

## 1. What you need

| Item | Free | Notes |
|---|---|---|
| Windows 10 / 11 PC | — | Any modern Windows PC |
| Python 3.12+ | free | https://www.python.org/downloads/ — tick **"Add python.exe to PATH"** during setup |
| PostgreSQL 16 (optional, recommended for production later) | free | https://www.postgresql.org/download/windows/ — remember the `postgres` password you set |
| A Telegram bot token | free | From [@BotFather](https://t.me/BotFather) — the bot is `@playpointbd_official_bot` (already recreated) |
| Internet connection | — | The bot must stay online to answer Telegram; localhost dashboard only works on this PC |

**Localhost limitation — read this first:** a locally running Telegram bot
only works while this PC is on, its runtime is running, and it is connected
to the internet. If the PC sleeps, shuts down, or loses internet, the bot
stops replying and the dashboard at http://127.0.0.1:8000 becomes
unavailable. This is a property of running locally, not a bug. A 24/7
public host removes this limitation — that decision is the owner's, later.

---

## 2. Install (first time)

1. Copy the whole `play-point` folder to `C:\PLAY_POINT\`.
2. Double-click **`START_PLAY_POINT.bat`**. It will:
   - create the virtual environment (`.venv`),
   - install the free dependencies from `requirements.txt`,
   - create `.env` from `.env.example` on first run and stop so you can add the token.
3. Open `C:\PLAY_POINT\.env` in Notepad and set:
   - `BOT_TOKEN=...` — paste the new token from the @BotFather chat.
     **Never share this token, never paste it into a chat, never commit it.**
   - `ADMIN_IDS=8502501681` — already the owner's Telegram ID; add more admin IDs separated by commas if needed.
   - `DATABASE_URL` — leave as the SQLite default for testing. For PostgreSQL, see step 3.
4. Run `START_PLAY_POINT.bat` again. The bot starts and the dashboard is at
   **http://127.0.0.1:8000** (login with your Telegram ID).

## 3. PostgreSQL (optional — the production target)

SQLite is the built-in default and is fine for testing. For the real run,
PostgreSQL is the configured target:

```sql
-- In psql (or pgAdmin), as the postgres user:
CREATE DATABASE play_point;
CREATE USER playpoint WITH PASSWORD 'choose-a-strong-password';
GRANT ALL PRIVILEGES ON DATABASE play_point TO playpoint;
```

Then in `.env`:

```ini
DATABASE_URL=postgresql+asyncpg://playpoint:YOUR-PASSWORD@127.0.0.1:5432/play_point
```

Run the migrations once (they create all 28 tables + the ledger-immutability
trigger):

```bat
.venv\Scripts\activate.bat
alembic upgrade head
python scripts\init_db.py
```

> `scripts\init_db.py` is idempotent — safe to run again; it creates missing
> tables/roles and bootstraps the super admin from `ADMIN_IDS`.

## 4. Everyday use

| Script | What it does |
|---|---|
| `START_PLAY_POINT.bat` | Starts bot + dashboard. Keep the window open. |
| `STOP_PLAY_POINT.bat` | Stops the bot (uses the PID file in `logs\`). |
| `CHECK_PLAY_POINT.bat` | Health check: Python, dependencies, `.env`, database, dashboard. |
| `BACKUP_PLAY_POINT.bat` | Timestamped copy of the SQLite DB into `backups\`. |

### After the first start — setup that only the owner does

1. **Products & prices** — open the dashboard → **Products** / **Pricing**, or
   use `/admin` in Telegram. Nothing has a price until you set one
   (a product with no price is shown as "not configured" and cannot be ordered).
2. **Payment methods** — dashboard → **Payment Methods**: add bKash / Nagad /
   Rocket / Bank Transfer with the account name + number customers pay to.
   Verification is **manual by an admin only** — there is no automatic
   payment verification and no unofficial payment API anywhere in this code.
3. **Roles** — dashboard → **Roles**: grant `order_manager`, `finance_manager`
   or `support_manager` to helpers. `super_admin` is the owner.
4. **Profile photo** — set the bot's picture in @BotFather (`/setuserpic`).

### Restarting

Just run `START_PLAY_POINT.bat` again. The database is kept in
`data\play_point.db` (SQLite) or PostgreSQL — orders, wallets and users survive
restarts.

### Keep-alive (optional, Linux/VM only)

On a Linux machine, `scripts/keep_alive.sh` restarts the bot if it stopped.
Add it to cron (every 10 minutes):

```
*/10 * * * * /path/to/play-point/scripts/keep_alive.sh
```

## 5. Testing before going live

```bat
.venv\Scripts\activate.bat
pytest -v
```

Tests use a throwaway in-memory SQLite database and mocked Telegram objects —
no real token, no real money, no live Telegram calls. They cover the user
journey, wallet safety (double-spend / double-refund / double-confirm are
refused), admin permissions, DB constraints and error recovery.

## 6. Backup & restore

- **SQLite:** run `BACKUP_PLAY_POINT.bat` — copies are in `backups\`. To
  restore, stop the bot, copy a backup over `data\play_point.db`, start again.
- **PostgreSQL:** `pg_dump -U playpoint -d play_point -F c -f backups\play_point-<date>.dump`
  and restore with `pg_restore -U playpoint -d play_point <file>`.
- The dashboard also has a **Database Backup** module (SQLite download).

## 7. Security notes

- `.env` holds the bot token — it is in `.gitignore` and must never be shared.
- The bot token is never logged (logs show `***SET***` only).
- Money is stored as `Decimal` (never float) in an immutable ledger; refunds
  are reversing entries, never edits.
- Every admin action is permission-checked and written to the activity log.
- The dashboard binds to `127.0.0.1` only — it is not reachable from the
  internet. Do not expose it publicly.

## 8. Troubleshooting

| Symptom | Fix |
|---|---|
| `python` not found | Reinstall Python with "Add python.exe to PATH" ticked. |
| Bot exits with "BOT_TOKEN missing" | Paste the token from @BotFather into `.env`. |
| Dashboard shows "Not configured" for a product | Set a price in Products / Pricing first. |
| "Duplicate order" error | The user already has a pending order for that product — approve/reject/cancel it first. |
| Bot stops replying | PC asleep / offline, or the window was closed. Run `START_PLAY_POINT.bat` again. |
| `alembic upgrade head` fails on Postgres | Check `DATABASE_URL` and that PostgreSQL is running. |
