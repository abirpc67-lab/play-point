"""PLAY POINT — payment screenshot proofs.

Buy orders and deposits must carry a payment screenshot (owner order
30 Nov 22:28): the photo is downloaded from Telegram, stored on disk in
the proofs dir (``/data/proofs`` on Render), and its filename recorded
on the order / deposit row. The flow is two-phase — the photo is first
saved as a temp file (``tmp_<file_unique_id>.jpg``) while the user is
still confirming, then renamed to ``order_<id>.jpg`` /
``deposit_<id>.jpg`` once the record exists.
"""
from __future__ import annotations

import logging
from pathlib import Path

from app.config import get_settings

logger = logging.getLogger("play_point.proofs")


def proof_dir() -> Path:
    """Proofs folder (created on demand)."""
    directory = get_settings().proof_directory
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def tmp_proof_filename(file_unique_id: str) -> str:
    safe = "".join(c for c in file_unique_id if c.isalnum() or c in ("-", "_"))
    return f"tmp_{safe}.jpg"


def proof_filename(kind: str, record_id: int) -> str:
    """Final filename for a stored proof: ``order_12.jpg`` /
    ``deposit_7.jpg`` / ``perks_3.jpg`` (Play Points Perks payment)."""
    return f"{kind}_{int(record_id)}.jpg"


def is_proof_filename(name: str) -> bool:
    """Guard for the web proof route: only plain filenames we generate."""
    if not name or "/" in name or "\\" in name or ".." in name:
        return False
    base, _, ext = name.partition(".")
    if ext.lower() not in ("jpg", "jpeg", "png"):
        return False
    kind, _, record = base.partition("_")
    return kind in ("order", "deposit", "perks", "tmp") and record.replace("-", "").replace("_", "").isalnum()


def pick_photo(message) -> object | None:
    """The largest photo, or an image document, from a message (else None)."""
    photos = getattr(message, "photo", None)
    if photos:
        return photos[-1]
    doc = getattr(message, "document", None)
    if doc is not None and str(getattr(doc, "mime_type", "")).startswith("image/"):
        return doc
    return None


async def download_proof(bot, message, directory: Path | None = None) -> Path:
    """Download the message's photo to a temp file; returns its path.

    Raises ValueError when the message carries no photo / image.
    """
    photo = pick_photo(message)
    if photo is None:
        raise ValueError("no photo in message")
    folder = directory or proof_dir()
    dest = folder / tmp_proof_filename(photo.file_unique_id)
    await bot.download(photo, destination=dest)
    logger.info("Proof photo downloaded to %s", dest)
    return dest


def finalize_proof(tmp_path: Path | str, kind: str, record_id: int) -> str:
    """Rename a temp proof to its final name; returns the stored filename."""
    tmp = Path(tmp_path)
    final = tmp.parent / proof_filename(kind, record_id)
    tmp.replace(final)
    logger.info("Proof finalised: %s -> %s", tmp, final)
    return final.name


def discard_proof(tmp_path: Path | str | None) -> None:
    """Best-effort delete of a temp proof (cancel / replace / abandon)."""
    if not tmp_path:
        return
    try:
        Path(tmp_path).unlink(missing_ok=True)
    except OSError:
        pass
