"""Helper untuk membaca daftar file dan mengunduh gambar dari folder Google Drive publik."""

from __future__ import annotations

import html
import re
import time
from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

import requests
from bs4 import BeautifulSoup

SUPPORTED_IMAGE_EXTS = (".tif", ".tiff", ".png", ".jpg", ".jpeg", ".bmp", ".webp")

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
    """Metadata file gambar di folder Google Drive publik."""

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
        "Format URL folder Google Drive tidak dikenali. "
        "Contoh yang valid: https://drive.google.com/drive/folders/1lIxUqmhf..."
    )


def _is_supported_image(filename: str) -> bool:
    return filename.lower().endswith(SUPPORTED_IMAGE_EXTS)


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
    """Fallback parser bila embeddedfolderview tidak mengembalikan entri."""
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
    """Ambil daftar file gambar LJK dari folder Google Drive publik (Anyone with the link)."""
    folder_id = extract_folder_id(folder_id_or_url)
    embedded_url = f"https://drive.google.com/embeddedfolderview?id={folder_id}#list"

    try:
        resp = requests.get(embedded_url, headers=_HEADERS, timeout=timeout)
    except requests.RequestException as exc:
        raise ConnectionError(f"Gagal terhubung ke Google Drive: {exc}") from exc

    if resp.status_code in (401, 403, 404):
        raise PermissionError(
            "Folder Google Drive tidak dapat diakses. Pastikan folder diset "
            "'Anyone with the link' (Siapa saja yang memiliki link -> Pelihat)."
        )
    if resp.status_code != 200:
        raise RuntimeError(f"Google Drive mengembalikan status HTTP {resp.status_code}.")

    lowered = resp.text.lower()
    if "accounts.google.com/servicelogin" in resp.url.lower() or (
        "sign in" in lowered and "flip-entry" not in lowered and "drive" in lowered
    ):
        raise PermissionError(
            "Folder ini bersifat privat dan meminta login Google. "
            "Ubah izin berbagi folder menjadi 'Anyone with the link'."
        )

    files = _parse_embedded_folder_html(resp.text)

    if not files:
        # Coba halaman folder reguler sebagai fallback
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
    """Unduh konten biner satu file Google Drive publik dengan retry & bypass confirm."""
    session = requests.Session()
    url = f"https://drive.google.com/uc?export=download&id={file_id}"
    last_err: Exception | None = None

    for attempt in range(retries + 1):
        try:
            resp = session.get(url, headers=_HEADERS, timeout=timeout, allow_redirects=True)
            if resp.status_code != 200:
                raise RuntimeError(f"HTTP {resp.status_code} saat mengunduh file {file_id}.")

            content_type = resp.headers.get("Content-Type", "").lower()
            if "text/html" in content_type:
                # Tangani halaman konfirmasi virus scan dari drive.usercontent.google.com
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
                    f"File {file_id} tidak mengembalikan gambar (kemungkinan privat atau kuota unduh terlampaui)."
                )

            return resp.content
        except Exception as exc:
            last_err = exc
            if attempt < retries:
                time.sleep(0.8 * (attempt + 1))

    raise RuntimeError(f"Gagal mengunduh file {file_id}: {last_err}")
