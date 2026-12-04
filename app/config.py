"""PLAY POINT — configuration.

All settings come from environment variables (loaded from ``.env``).
Secrets are never printed: ``__repr__`` masks the bot token.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


def _admin_ids(raw: str) -> set[int]:
    out: set[int] = set()
    for part in raw.split(","):
        part = part.strip()
        if part.isdigit():
            out.add(int(part))
    return out


@dataclass
class Settings:
    bot_token: str = field(default_factory=lambda: os.getenv("BOT_TOKEN", ""))
    database_url: str = field(
        default_factory=lambda: os.getenv(
            "DATABASE_URL", "sqlite+aiosqlite:///./data/play_point.db"
        )
    )
    admin_ids: set[int] = field(
        default_factory=lambda: _admin_ids(os.getenv("ADMIN_IDS", ""))
    )
    log_level: str = field(default_factory=lambda: os.getenv("LOG_LEVEL", "INFO"))
    web_host: str = field(default_factory=lambda: os.getenv("WEB_HOST", "127.0.0.1"))
    web_port: int = field(
        default_factory=lambda: int(
            os.getenv("WEB_PORT", os.getenv("PORT", "8000"))
        )
    )  # Render injects PORT; WEB_PORT wins when set explicitly.
    web_secret_key: str = field(
        default_factory=lambda: os.getenv(
            "WEB_SECRET_KEY", "play-point-dev-secret-change-me"
        )
    )
    maintenance_mode: bool = field(
        default_factory=lambda: os.getenv("MAINTENANCE_MODE", "false").lower()
        in ("1", "true", "yes", "on")
    )
    default_language: str = field(
        default_factory=lambda: os.getenv("DEFAULT_LANGUAGE", "en")
    )
    proof_dir: str = field(default_factory=lambda: os.getenv("PROOF_DIR", ""))

    @property
    def proof_directory(self) -> "Path":
        """Where payment screenshots live. PROOF_DIR wins; otherwise the
        ``proofs`` folder next to the SQLite file (``/data/proofs`` on
        Render), falling back to ``./data/proofs`` for Postgres."""
        if self.proof_dir:
            return Path(self.proof_dir)
        url = self.database_url
        if url.startswith("sqlite"):
            path_part = url.split("sqlite+aiosqlite:///")[-1].split("?")[0]
            if path_part and path_part != ":memory:":
                return Path(path_part).parent / "proofs"
        return Path("data/proofs")

    @property
    def force_join_chat_ids(self) -> list[int]:
        """Groups users must join before using the bot (FORCE_JOIN_CHAT_IDS,
        comma-separated Telegram chat IDs, same order as join.GROUP_LINKS)."""
        out: list[int] = []
        for part in os.getenv("FORCE_JOIN_CHAT_IDS", "").split(","):
            part = part.strip()
            if part.lstrip("-").isdigit():
                out.append(int(part))
        return out

    @property
    def payment_proof_chat_id(self) -> int:
        """Payment Proof group chat ID (PAYMENT_PROOF_CHAT_ID).

        Approved orders/deposits are auto-posted there. Defaults to the
        first force-join group (the Payment Proof group) when the env var
        is unset, else -1006095775950."""
        raw = os.getenv("PAYMENT_PROOF_CHAT_ID", "").strip()
        if raw.lstrip("-").isdigit():
            return int(raw)
        if self.force_join_chat_ids:
            return self.force_join_chat_ids[0]
        return -1006095775950

    def __repr__(self) -> str:  # never leak the token in logs
        token = "***SET***" if self.bot_token else "***MISSING***"
        return (
            f"Settings(bot_token={token}, database_url={self.database_url!r}, "
            f"admin_ids={sorted(self.admin_ids)}, web={self.web_host}:{self.web_port}, "
            f"maintenance={self.maintenance_mode}, lang={self.default_language})"
        )

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def is_postgres(self) -> bool:
        return self.database_url.startswith(("postgresql", "postgres"))


@lru_cache
def get_settings() -> Settings:
    return Settings()
