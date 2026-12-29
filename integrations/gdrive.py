"""Integrasi Google Drive privat (Service Account via st.secrets) & fallback folder publik."""

from __future__ import annotations

import html
import re
import time
from dataclasses import dataclass
from typing import Any, Mapping
from urllib.parse import parse_qs, urlparse

import requests
from bs4 import BeautifulSoup

SUPPORTED_IMAGE_EXTS = (".tif", ".tiff", ".png", ".jpg", ".jpeg", ".bmp", ".webp")
DRIVE_READONLY_SCOPE = "https://www.googleapis.com/auth/drive.readonly"

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "id-ID,id;q=0.9,en-US;q=0.8,en;q=0.7",
}


@dataclass(frozen=True)
class DriveFile:
    """Metadata file gambar di folder Google Drive."""

    file_id: str
    name: str
    url: str


def extract_folder_id(url_or_id: str) -> str:
    """Ekstrak ID folder Google Drive dari URL atau ID mentah."""
    raw = (url_or_id or "").strip()
    if not raw:
        raise ValueError("URL atau ID folder Google Drive masih kosong.")

    if re.fullmatch(r"[A-Za-z0-9_-]{10,}", raw):
        return raw

    parsed = urlparse(raw)
    match = re.search(r"/folders/([A-Za-z0-9_-]{10,})", parsed.path)
    if match:
        return match.group(1)

    qs = parse_qs(parsed.query)
    if "id" in qs and qs["id"]:
        candidate = qs["id"][0].strip()
        if re.fullmatch(r"[A-Za-z0-9_-]{10,}", candidate):
            return candidate

    raise ValueError(
        "Format alamat folder Google Drive tidak dikenali. "
        "Salin alamat folder lengkap dari Google Drive atau masukkan ID foldernya."
    )


def get_secret_drive_folder_id(secrets: Mapping[str, Any] | None = None) -> str:
    """Ambil ID folder Drive dari st.secrets tanpa mengekspos di kode sumber."""
    if secrets is None:
        return ""
    try:
        drive_sec = secrets.get("drive") if hasattr(secrets, "get") else None
        if isinstance(drive_sec, Mapping):
            raw = str(drive_sec.get("folder_id") or drive_sec.get("folder_url") or "").strip()
            if raw:
                return extract_folder_id(raw)
    except Exception:
        return ""
    return ""


def get_service_account_info(secrets: Mapping[str, Any] | None = None) -> dict[str, Any] | None:
    """Ambil kredensial Service Account dari st.secrets['gcp_service_account']."""
    if secrets is None:
        return None
    try:
        sa = secrets.get("gcp_service_account") if hasattr(secrets, "get") else None
        if isinstance(sa, Mapping) and sa.get("client_email") and sa.get("private_key"):
            return dict(sa)
    except Exception:
        return None
    return None


def _get_service_account_token(sa_info: Mapping[str, Any]) -> str:
    from google.auth.transport.requests import Request as GoogleAuthRequest
    from google.oauth2 import service_account

    creds = service_account.Credentials.from_service_account_info(
        dict(sa_info),
        scopes=[DRIVE_READONLY_SCOPE],
    )
    creds.refresh(GoogleAuthRequest())
    if not creds.token:
        raise PermissionError("Gagal mendapatkan token akses dari Service Account Google.")
    return str(creds.token)


def _is_supported_image(filename: str) -> bool:
    return filename.lower().endswith(SUPPORTED_IMAGE_EXTS)


def list_private_folder_files(
    folder_id_or_url: str,
    sa_info: Mapping[str, Any],
    timeout: int = 20,
) -> list[DriveFile]:
    """Ambil daftar file gambar dari folder Google Drive privat menggunakan Service Account."""
    folder_id = extract_folder_id(folder_id_or_url)
    token = _get_service_account_token(sa_info)
    headers = {"Authorization": f"Bearer {token}"}
    files: list[DriveFile] = []
    page_token: str | None = None

    while True:
        params: dict[str, Any] = {
            "q": f"'{folder_id}' in parents and trashed = false",
            "fields": "nextPageToken, files(id, name, mimeType)",
            "pageSize": 200,
            "supportsAllDrives": "true",
            "includeItemsFromAllDrives": "true",
        }
        if page_token:
            params["pageToken"] = page_token
        try:
            resp = requests.get(
                "https://www.googleapis.com/drive/v3/files",
                headers=headers,
                params=params,
                timeout=timeout,
            )
        except requests.RequestException as exc:
            raise ConnectionError(f"Gagal terhubung ke Google Drive API: {exc}") from exc

        if resp.status_code in (401, 403, 404):
            raise PermissionError(
                "Folder Drive privat tidak bisa diakses Service Account. "
                "Pastikan folder sudah dibagikan ke email Service Account sebagai Pelihat."
            )
        if resp.status_code != 200:
            raise RuntimeError(f"Google Drive API mengembalikan status HTTP {resp.status_code}.")

        payload = resp.json()
        for item in payload.get("files", []):
            fid = str(item.get("id", "")).strip()
            name = str(item.get("name", "")).strip()
            if fid and name and _is_supported_image(name):
                files.append(
                    DriveFile(
                        file_id=fid,
                        name=name,
                        url=f"https://drive.google.com/file/d/{fid}/view",
                    )
                )
        page_token = payload.get("nextPageToken")
        if not page_token:
            break

    files.sort(key=lambda f: f.name.lower())
    return files


def download_private_file(
    file_id: str,
    sa_info: Mapping[str, Any],
    timeout: int = 30,
    retries: int = 2,
) -> bytes:
    """Unduh konten biner satu file dari folder Google Drive privat."""
    token = _get_service_account_token(sa_info)
    headers = {"Authorization": f"Bearer {token}"}
    url = f"https://www.googleapis.com/drive/v3/files/{file_id}"
    last_err: Exception | None = None

    for attempt in range(retries + 1):
        try:
            resp = requests.get(
                url,
                headers=headers,
                params={"alt": "media", "supportsAllDrives": "true"},
                timeout=timeout,
            )
            if resp.status_code == 200:
                return resp.content
            raise RuntimeError(f"HTTP {resp.status_code} saat mengunduh file privat.")
        except Exception as exc:
            last_err = exc
            if attempt < retries:
                time.sleep(0.8 * (attempt + 1))

    raise RuntimeError(f"Gagal mengunduh file {file_id}: {last_err}")


def _parse_embedded_folder_html(body: str) -> list[DriveFile]:
    soup = BeautifulSoup(body, "html.parser")
    files: list[DriveFile] = []
    seen_ids: set[str] = set()

    for entry in soup.select("div.flip-entry"):
        entry_id = entry.get("id", "")
        if not entry_id.startswith("entry-"):
            continue
        file_id = entry_id[len("entry-") :].strip()
        title_el = entry.select_one(".flip-entry-title")
        name = title_el.get_text(strip=True) if title_el else ""
        if not file_id or not name or file_id in seen_ids:
            continue
        if _is_supported_image(name):
            seen_ids.add(file_id)
            files.append(
                DriveFile(
                    file_id=file_id,
                    name=name,
                    url=f"https://drive.google.com/file/d/{file_id}/view",
                )
            )
    return files


def _parse_folder_fallback_html(body: str) -> list[DriveFile]:
    unescaped = html.unescape(body)
    pattern = re.compile(
        r'\["([A-Za-z0-9_-]{20,})",\s*"[^"]*",\s*"([^"]+\.(?:tif|tiff|png|jpg|jpeg|bmp|webp))"',
        re.IGNORECASE,
    )
    files: list[DriveFile] = []
    seen_ids: set[str] = set()
    for file_id, name in pattern.findall(unescaped):
        if file_id not in seen_ids and _is_supported_image(name):
            seen_ids.add(file_id)
            files.append(
                DriveFile(
                    file_id=file_id,
                    name=name,
                    url=f"https://drive.google.com/file/d/{file_id}/view",
                )
            )
    return files


def list_public_folder_files(folder_id_or_url: str, timeout: int = 20) -> list[DriveFile]:
    """Ambil daftar file gambar dari folder Google Drive publik."""
    folder_id = extract_folder_id(folder_id_or_url)
    embedded_url = f"https://drive.google.com/embeddedfolderview?id={folder_id}#list"

    try:
        resp = requests.get(embedded_url, headers=_HEADERS, timeout=timeout)
    except requests.RequestException as exc:
        raise ConnectionError(f"Gagal terhubung ke Google Drive: {exc}") from exc

    if resp.status_code in (401, 403, 404):
        raise PermissionError(
            "Folder Google Drive tidak dapat diakses. Gunakan Service Account (folder privat) "
            "atau pastikan izin berbagi folder sudah sesuai."
        )
    if resp.status_code != 200:
        raise RuntimeError(f"Google Drive mengembalikan status HTTP {resp.status_code}.")

    lowered = resp.text.lower()
    if "accounts.google.com/servicelogin" in resp.url.lower() or (
        "sign in" in lowered and "flip-entry" not in lowered and "drive" in lowered
    ):
        raise PermissionError(
            "Folder ini bersifat privat. Konfigurasikan Service Account di st.secrets "
            "agar aplikasi dapat mengakses folder privat dengan aman."
        )

    files = _parse_embedded_folder_html(resp.text)
    if not files:
        try:
            fallback_resp = requests.get(
                f"https://drive.google.com/drive/folders/{folder_id}",
                headers=_HEADERS,
                timeout=timeout,
            )
            if fallback_resp.status_code == 200:
                files = _parse_folder_fallback_html(fallback_resp.text)
        except requests.RequestException:
            pass

    files.sort(key=lambda f: f.name.lower())
    return files


def download_public_file(file_id: str, timeout: int = 30, retries: int = 2) -> bytes:
    """Unduh konten biner satu file Google Drive publik."""
    session = requests.Session()
    url = f"https://drive.google.com/uc?export=download&id={file_id}"
    last_err: Exception | None = None

    for attempt in range(retries + 1):
        try:
            resp = session.get(url, headers=_HEADERS, timeout=timeout, allow_redirects=True)
            if resp.status_code != 200:
                raise RuntimeError(f"HTTP {resp.status_code} saat mengunduh file.")

            content_type = resp.headers.get("Content-Type", "").lower()
            if "text/html" in content_type:
                soup = BeautifulSoup(resp.text, "html.parser")
                form = soup.find("form", id="download-form")
                if form and form.get("action"):
                    params = {
                        inp.get("name"): inp.get("value", "")
                        for inp in form.find_all("input")
                        if inp.get("name")
                    }
                    resp = session.get(
                        form["action"],
                        params=params,
                        headers=_HEADERS,
                        timeout=timeout,
                        allow_redirects=True,
                    )
                    content_type = resp.headers.get("Content-Type", "").lower()

            if "text/html" in content_type or resp.content[:15].lower().startswith(b"<!doctype html"):
                raise PermissionError(
                    "File tidak dapat diunduh (kemungkinan folder privat atau kuota unduh penuh)."
                )

            return resp.content
        except Exception as exc:
            last_err = exc
            if attempt < retries:
                time.sleep(0.8 * (attempt + 1))

    raise RuntimeError(f"Gagal mengunduh file {file_id}: {last_err}")


def list_folder_files(
    folder_id_or_url: str,
    sa_info: Mapping[str, Any] | None = None,
    timeout: int = 20,
) -> list[DriveFile]:
    """Router: gunakan Service Account (privat) bila tersedia, jika tidak fallback publik."""
    if sa_info is not None:
        return list_private_folder_files(folder_id_or_url, sa_info=sa_info, timeout=timeout)
    return list_public_folder_files(folder_id_or_url, timeout=timeout)


def download_drive_file(
    file_id: str,
    sa_info: Mapping[str, Any] | None = None,
    timeout: int = 30,
    retries: int = 2,
) -> bytes:
    """Router: unduh file lewat Service Account bila tersedia, jika tidak fallback publik."""
    if sa_info is not None:
        return download_private_file(file_id, sa_info=sa_info, timeout=timeout, retries=retries)
    return download_public_file(file_id, timeout=timeout, retries=retries)
