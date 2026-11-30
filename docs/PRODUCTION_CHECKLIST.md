# PLAY POINT — Production Checklist

> **Production status: INACTIVE.** This project is in TEST MODE.
> Do NOT activate production, do NOT take real customer money, and do NOT
> deploy publicly until the owner has read and ticked every item below and
> given manual approval.

---

## Owner approval (manual — nothing here is automatic)

- [ ] **I have read this checklist and approve production activation.**
- [ ] Host chosen: ______________________ (name)
- [ ] Monthly cost of that host: ৳________ / $________ (must be ৳0 or an amount I explicitly approved)
- [ ] Domain / public URL (if any): ______________________
- [ ] Date of activation: ______________________

## Before activation

- [ ] Bot token is in `.env` on the host (never in chat, files or Git).
- [ ] `ADMIN_IDS` lists only the real owners/admins.
- [ ] PostgreSQL is the database (not the SQLite dev fallback) and has a
      working backup schedule (`pg_dump` tested end-to-end, restore tested once).
- [ ] All products have prices set (Buy price + Sell rate) — nothing left as
      "not configured".
- [ ] Payment methods configured (bKash / Nagad / Rocket / Bank Transfer)
      with the correct account names and numbers.
- [ ] Test orders completed end-to-end: buy → admin approve → receipt PDF;
      sell → admin approve → payout in wallet; cancellation → refund.
- [ ] `pytest -v` is green on the deployment machine.
- [ ] Maintenance mode tested (turn it on, confirm users see the notice,
      turn it off).
- [ ] Support flow tested (user opens a ticket, admin replies, ticket closes).
- [ ] Referral + coupon behaviour checked (if they will be used).
- [ ] Bot profile photo set in @BotFather (`/setuserpic`).
- [ ] A second admin exists (so the bot is not locked to one person).
- [ ] Privacy: customers are told how their Telegram ID / payment reference
      is used; no data is shared with third parties.
- [ ] Real-money warning: all test data is cleared or clearly separated from
      live data before the first real order.

## Hosting options (free, for reference — no decision made)

| Host | Free tier | Notes |
|---|---|---|
| Railway trial | $5 credit / 30 days, no card | Trial only — expires |
| Railway Hobby | ~$8.65/mo | Paid — needs approval |
| Fly.io | ~$4.50–5/mo | Needs a card |
| Hetzner CX22 | ~€3.79–4.35/mo | Paid |
| DigitalOcean | ~$6/mo | Paid |
| Render | ~$13–20/mo | Sleeps on free tier — unsuitable |
| Free Postgres | Neon / Supabase | For the database if the host has none |

**Current decision: localhost only.** The owner said hosting comes later
("render pora add korbo").

## After activation (first week)

- [ ] Daily: check the dashboard Overview (orders, pending deposits, tickets).
- [ ] Daily: reconcile wallets (dashboard → Wallet → Reconcile).
- [ ] Weekly: download a database backup and store it off the server.
- [ ] Weekly: review the Security Logs for failed logins / odd activity.
- [ ] Any suspicious payment or order: freeze the user, check the ledger,
      refund as a reversing entry — never edit the ledger directly.
