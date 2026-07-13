"""
Admin-key guard for destructive/expensive endpoints.

Policy:
- If ADMIN_API_KEY is set in the environment, protected endpoints require a
  matching X-Admin-Key request header (403 otherwise).
- If ADMIN_API_KEY is unset (local dev / demo), endpoints stay open but a
  warning is logged once so the gap is visible in production logs.

Set ADMIN_API_KEY on any public deployment.
"""
import logging
import os
import secrets

from fastapi import Header, HTTPException

logger = logging.getLogger(__name__)
_warned = False


def require_admin_key(x_admin_key: str | None = Header(None)) -> None:
    global _warned
    expected = os.getenv("ADMIN_API_KEY", "")

    if not expected:
        if not _warned:
            logger.warning(
                "ADMIN_API_KEY not set — destructive endpoints are UNPROTECTED. "
                "Set it in production."
            )
            _warned = True
        return

    # constant-time compare — avoid leaking key prefix via timing
    if not (x_admin_key and secrets.compare_digest(x_admin_key, expected)):
        raise HTTPException(status_code=403, detail="Invalid or missing X-Admin-Key header")
