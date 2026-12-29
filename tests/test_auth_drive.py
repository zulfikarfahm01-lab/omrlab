"""Unit test untuk kode akses panitia & konfigurasi Google Drive privat."""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from integrations.auth import get_configured_access_code, is_auth_enabled, verify_access_code
from integrations.gdrive import (
    extract_folder_id,
    get_secret_drive_folder_id,
    get_service_account_info,
)


def test_access_code_auth() -> None:
    fake_secrets = {"auth": {"access_code": "PANITIA2026"}}
    assert is_auth_enabled(fake_secrets) is True
    assert get_configured_access_code(fake_secrets) == "PANITIA2026"
    assert verify_access_code("PANITIA2026", "PANITIA2026") is True
    assert verify_access_code("  PANITIA2026 ", "PANITIA2026") is True
    assert verify_access_code("SALAH", "PANITIA2026") is False

    empty_secrets = {}
    assert is_auth_enabled(empty_secrets) is False


def test_drive_secrets_and_no_hardcoded_folder() -> None:
    fake_secrets = {
        "drive": {"folder_id": "https://drive.google.com/drive/folders/1AbCdEfGhIjKlMnOpQrStUvWxYz"},
        "gcp_service_account": {
            "client_email": "omr@proj.iam.gserviceaccount.com",
            "private_key": "-----BEGIN PRIVATE KEY-----\nFAKE\n-----END PRIVATE KEY-----\n",
        },
    }
    assert get_secret_drive_folder_id(fake_secrets) == "1AbCdEfGhIjKlMnOpQrStUvWxYz"
    sa = get_service_account_info(fake_secrets)
    assert sa is not None and sa["client_email"] == "omr@proj.iam.gserviceaccount.com"
    assert get_service_account_info({}) is None
    assert extract_folder_id("1AbCdEfGhIjKlMnOpQrStUvWxYz") == "1AbCdEfGhIjKlMnOpQrStUvWxYz"

    # Pastikan tidak ada link folder asli yang ter-hardcode di app.py
    app_src = (PROJECT_ROOT / "app.py").read_text(encoding="utf-8")
    assert "1lIxUqmhfREj8vc9ZUhif6ro0jDMeWrtM" not in app_src


if __name__ == "__main__":
    test_access_code_auth()
    test_drive_secrets_and_no_hardcoded_folder()
    print("All auth & drive tests passed!")
