"""PLAY POINT — PDF receipts (fpdf2).

Receipts are stored under ``data/receipts/`` and linked from the receipts
table. Account numbers are always masked (last 3 chars only).
"""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from fpdf import FPDF

from app.models import Receipt
from app.utils import generate_receipt_number, money_str


def _latin1(text: str) -> str:
    """Make a string safe for fpdf2 core fonts (Latin-1 only).

    Core fonts cannot render Bengali, the taka sign or typographic
    punctuation, so map the common ones and drop the rest.
    """
    replacements = {
        "—": "-", "–": "-", "“": '"', "”": '"', "‘": "'", "’": "'",
        "…": "...", "৳": "Tk ", "•": "-",
    }
    for src, dst in replacements.items():
        text = text.replace(src, dst)
    return text.encode("latin-1", "replace").decode("latin-1")


def receipt_dir() -> Path:
    path = Path("data/receipts")
    path.mkdir(parents=True, exist_ok=True)
    return path


def build_receipt_pdf(receipt: Receipt, *, buyer_name: str = "") -> Path:
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=20)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 18)
    pdf.cell(0, 12, "PLAY POINT", new_x="LMARGIN", new_y="NEXT", align="C")
    pdf.set_font("Helvetica", "", 11)
    pdf.cell(0, 8, "Transaction Receipt", new_x="LMARGIN", new_y="NEXT", align="C")
    pdf.ln(6)
    rows = [
        ("Receipt No", receipt.receipt_number),
        ("Transaction ID", receipt.transaction_id),
        ("Order ID", str(receipt.order_id or "-")),
        ("Customer", buyer_name or f"user {receipt.user_id}"),
        ("Amount", f"{money_str(receipt.amount)} BDT"),
        ("Payment Method", receipt.payment_method or "-"),
        ("Issued", receipt.issued_at.strftime("%Y-%m-%d %H:%M UTC")),
    ]
    pdf.set_font("Helvetica", "", 12)
    for label, value in rows:
        pdf.set_font("Helvetica", "B", 12)
        pdf.cell(45, 9, _latin1(label))
        pdf.set_font("Helvetica", "", 12)
        pdf.cell(0, 9, _latin1(str(value)), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(6)
    pdf.set_font("Helvetica", "I", 10)
    pdf.multi_cell(
        0, 7,
        _latin1(
            "This receipt confirms the transaction above. "
            "Payments are verified manually by an admin - no automatic "
            "payment verification is performed by PLAY POINT."
        ),
    )
    out = receipt_dir() / f"{receipt.receipt_number}.pdf"
    pdf.output(str(out))
    return out


async def create_receipt(
    session, *, user_id: int, transaction_id: str, order_id: int | None,
    amount, payment_method: str | None, buyer_name: str = "",
) -> Receipt:
    receipt = Receipt(
        receipt_number=generate_receipt_number(),
        transaction_id=transaction_id,
        order_id=order_id,
        user_id=user_id,
        amount=Decimal(str(amount)),
        payment_method=payment_method,
    )
    session.add(receipt)
    await session.flush()
    path = build_receipt_pdf(receipt, buyer_name=buyer_name)
    receipt.pdf_path = str(path)
    await session.commit()
    return receipt
