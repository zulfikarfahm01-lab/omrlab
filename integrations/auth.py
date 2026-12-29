"""Gerbang kode akses panitia menggunakan st.secrets dan isolasi sesi."""

from __future__ import annotations

import hmac
import os
from typing import Any, Mapping


def get_configured_access_code(secrets: Mapping[str, Any] | None = None) -> str:
    """Ambil kode akses panitia dari st.secrets atau environment variable."""
    if secrets is not None:
        try:
            auth_sec = secrets.get("auth") if hasattr(secrets, "get") else None
            if isinstance(auth_sec, Mapping) and auth_sec.get("access_code"):
                return str(auth_sec["access_code"]).strip()
            if hasattr(secrets, "get") and secrets.get("access_code"):
                return str(secrets["access_code"]).strip()
        except Exception:
            pass
    return os.environ.get("OMR_ACCESS_CODE", "").strip()


def verify_access_code(submitted: str, expected: str) -> bool:
    """Bandingkan kode akses secara aman (constant-time)."""
    if not expected:
        return True
    return hmac.compare_digest(submitted.strip(), expected.strip())


def is_auth_enabled(secrets: Mapping[str, Any] | None = None) -> bool:
    """Kembalikan True jika kode akses panitia telah dikonfigurasi."""
    return bool(get_configured_access_code(secrets))
