"""Admin stats, receipts (PDF), reports."""
from __future__ import annotations

from pathlib import Path

import pytest

from app.services import admin as admin_svc
from app.services import orders as orders_svc
from app.services import payments as payments_svc
from app.services import receipts as receipts_svc
from app.services import reports as reports_svc
from app.services import wallet as wallet_svc
from app.utils import utcnow
from tests.conftest import make_buy_product, make_method, make_user


async def test_admin_stats_are_real(session):
    user = await make_user(session, 501)
    await admin_svc.ensure_roles_exist(session)
    stats = await admin_svc.admin_stats(session)
    assert stats["users"] == 1
    assert stats["active_users"] == 1
    assert stats["orders"] == 0

    product = await make_buy_product(session, "Pack", "10.00")
    method = await make_method(session)
    await orders_svc.create_buy_order(session, user, product.id, "3", method.id, "REF1")
    stats = await admin_svc.admin_stats(session)
    assert stats["orders"] == 1
    assert stats["pending_orders"] == 1
    assert stats["buy_orders"] == 1
    assert stats["completed_orders"] == 0


async def test_receipt_pdf_created(session, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    user = await make_user(session, 502)
    method = await make_method(session)
    deposit = await payments_svc.create_deposit_request(
        session, user, method.id, "120.00", "REFPDF"
    )
    await wallet_svc.approve_deposit(session, deposit.id, admin_telegram_id=999)
    txns = await wallet_svc.list_transactions(session, user.id)
    txn = txns[0]
    receipt = await receipts_svc.create_receipt(
        session, user_id=user.id, transaction_id=txn.transaction_id,
        order_id=None, amount="120.00", payment_method="bKash",
        buyer_name="Test User",
    )
    assert receipt.receipt_number.startswith("RCPT-")
    pdf = Path(receipt.pdf_path)
    assert pdf.exists() and pdf.stat().st_size > 500
    assert pdf.read_bytes()[:4] == b"%PDF"


async def test_daily_and_monthly_reports(session):
    user = await make_user(session, 503)
    product = await make_buy_product(session, "Pack", "10.00")
    method = await make_method(session)
    order = await orders_svc.create_buy_order(session, user, product.id, "2", method.id, "REF")
    await orders_svc.set_order_status(session, order.id, "completed", 999)
    daily = await reports_svc.daily_report(session, utcnow())
    assert daily["orders"] == 1
    assert daily["completed_orders"] == 1
    assert daily["completed_volume_bdt"] == 20.0
    assert daily["new_users"] == 1
    monthly = await reports_svc.monthly_report(session, utcnow().year, utcnow().month)
    assert monthly["orders"] == 1
    assert monthly["completed_volume_bdt"] == 20.0


async def test_csv_exports(session):
    user = await make_user(session, 504)
    product = await make_buy_product(session, "Pack", "10.00")
    method = await make_method(session)
    await orders_svc.create_buy_order(session, user, product.id, "2", method.id, "REF")
    csv_text = await reports_svc.orders_csv(session)
    assert "order_number" in csv_text
    assert "PP-" in csv_text
    users_csv = await reports_svc.users_csv(session)
    assert "telegram_id" in users_csv
    assert "504" in users_csv
    tx_csv = await reports_svc.transactions_csv(session)
    assert "transaction_id" in tx_csv
