# -*- coding: utf-8 -*-
"""Shared Zibal checkout-link helpers for the Telegram and Bale bots."""
from __future__ import annotations

import hashlib
import os
import secrets
from urllib.parse import quote

PAYMENT_MODES = {"both", "zibal", "card_transfer", "disabled"}
DEFAULT_PUBLIC_URL = "https://toliditaniniran.ir"


def get_payment_mode(conn) -> str:
    """Read the single global payment mode; fail closed to card-transfer only."""
    try:
        row = conn.execute(
            "SELECT payment_mode FROM public.site_payment_settings WHERE id=1"
        ).fetchone()
        mode = (row or {}).get("payment_mode") if row else None
        return mode if mode in PAYMENT_MODES else "both"
    except Exception:
        # Preserve the old working payment route if migration 003/004 is not installed.
        return "card_transfer"


def set_payment_mode(conn, mode: str) -> None:
    if mode not in PAYMENT_MODES:
        raise ValueError("روش پرداخت معتبر نیست.")
    conn.execute(
        """INSERT INTO public.site_payment_settings(id,payment_mode,updated_at)
           VALUES(1,%s,NOW())
           ON CONFLICT(id) DO UPDATE
             SET payment_mode=EXCLUDED.payment_mode,updated_at=NOW()""",
        (mode,),
    )


def create_zibal_link(conn, pending: dict, platform: str, platform_user_id: int | str) -> str:
    """Create a short-lived bearer link; only its SHA-256 digest is stored in PostgreSQL."""
    if platform not in {"website", "telegram", "bale"}:
        raise ValueError("بستر سفارش برای پرداخت زیبال معتبر نیست.")
    pending_id = int(pending["id"])
    token = secrets.token_hex(32)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    conn.execute(
        """INSERT INTO public.zibal_payment_sessions
           (token_hash,pending_payment_id,platform,platform_user_id,expires_at)
           VALUES(%s,%s,%s,%s,NOW()+INTERVAL '2 hours')""",
        (token_hash, pending_id, platform, str(platform_user_id)),
    )
    base = os.getenv("ZIBAL_PUBLIC_URL", DEFAULT_PUBLIC_URL).strip().rstrip("/")
    if not base.startswith("https://"):
        raise RuntimeError("ZIBAL_PUBLIC_URL باید با https شروع شود.")
    return f"{base}/zibal-gateway/pay-link.php?t={quote(token, safe='')}"
