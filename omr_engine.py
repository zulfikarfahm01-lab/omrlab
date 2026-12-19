"""Engine OMR untuk membaca LJK format MAI Amanatul Ummah dari gambar scan."""

from __future__ import annotations

import io
from dataclasses import dataclass, field
from typing import Sequence

import cv2
import numpy as np
from PIL import Image, ImageOps

from template_config import (
    ANSWER_OPTIONS,
    BUBBLE_INNER_RADIUS,
    BUBBLE_OUTER_RADIUS,
    CANON_H,
    CANON_W,
    DOT_ABS_THRESHOLD,
    DOT_BORDERLINE_THRESHOLD,
    DOT_CONTRAST_MIN,
    JAWABAN_GRID,
    KELAS_GRID,
    KELAS_LABELS,
    LETTER_ABS_THRESHOLD,
    LETTER_BORDERLINE_THRESHOLD,
    LETTER_CONTRAST_MIN,
    MAPEL_COLUMNS,
    MAPEL_GRID,
    NAMA_CHARS,
    NAMA_GRID,
    NOPES_DIGITS,
    NOPES_GRID,
)


@dataclass
class OMRResult:
    """Hasil ekstraksi satu lembar LJK."""

    filename: str
    nama: str
    nopes: str
    kelas: str
    mapel: str
    jawaban: list[str]
    terjawab: int
    warnings: list[str] = field(default_factory=list)
    overlay_png: bytes | None = None
    error: str | None = None

    def to_dict(self) -> dict:
        """Konversi hasil ke dict siap ekspor JSON/CSV."""
        data = {
            "file": self.filename,
            "nama": self.nama,
            "nopes": self.nopes,
            "kelas": self.kelas,
            "mapel": self.mapel,
            "terjawab": self.terjawab,
            "warnings": self.warnings,
            "jawaban": {str(i + 1): ans for i, ans in enumerate(self.jawaban)},
        }
        if self.error:
            data["error"] = self.error
        return data


def load_image_gray(image_bytes: bytes) -> np.ndarray:
    """Muat gambar (termasuk 1-bit TIFF) via Pillow ke array grayscale uint8."""
    with Image.open(io.BytesIO(image_bytes)) as im:
        im = ImageOps.exif_transpose(im)
        return np.array(im.convert("L"), dtype=np.uint8)


def _order_quad_points(pts: np.ndarray) -> np.ndarray:
    """Urutkan 4 titik sudut menjadi [TL, TR, BR, BL]."""
    rect = np.zeros((4, 2), dtype="float32")
    s = pts.sum(axis=1)
    rect[0] = pts[np.argmin(s)]
    rect[2] = pts[np.argmax(s)]
    diff = np.diff(pts, axis=1)
    rect[1] = pts[np.argmin(diff)]
    rect[3] = pts[np.argmax(diff)]
    return rect


def _binarize_for_scan(gray: np.ndarray) -> np.ndarray:
    """Binarisasi adaptif/Otsu sehingga hasil konsisten untuk 1-bit TIFF maupun foto/gray."""
    unique_vals = len(np.unique(gray[::16, ::16]))
    if unique_vals <= 4:
        _, inv = cv2.threshold(gray, 128, 255, cv2.THRESH_BINARY_INV)
        return inv
    # Untuk scan grayscale/RGB atau foto, Otsu + fallback menjaga garis & arsiran pensil
    blur = cv2.GaussianBlur(gray, (3, 3), 0)
    _, inv = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    return inv


def detect_and_warp_frame(gray: np.ndarray) -> tuple[np.ndarray, dict]:
    """Deteksi bingkai hitam terluar LJK dan lakukan perspective warp ke ukuran kanonik."""
    h, w = gray.shape
    inv = _binarize_for_scan(gray)

    # Masking margin luar 20px untuk mengabaikan garis artefak tepi scanner
    margin = max(12, int(min(h, w) * 0.008))
    inv_masked = inv.copy()
    inv_masked[:margin, :] = 0
    inv_masked[-margin:, :] = 0
    inv_masked[:, :margin] = 0
    inv_masked[:, -margin:] = 0

    closed = cv2.morphologyEx(
        inv_masked,
        cv2.MORPH_CLOSE,
        cv2.getStructuringElement(cv2.MORPH_RECT, (11, 11)),
    )
    contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        raise ValueError("Bingkai luar LJK tidak ditemukan pada gambar.")

    cnt = max(contours, key=cv2.contourArea)
    area = cv2.contourArea(cnt)
    if area < 0.40 * w * h:
        raise ValueError(
            f"Bingkai luar LJK tidak terdeteksi utuh (area {area / (w * h):.1%} terlalu kecil)."
        )

    peri = cv2.arcLength(cnt, True)
    best_quad = None
    for eps in (0.01, 0.015, 0.02, 0.03, 0.04, 0.05):
        approx = cv2.approxPolyDP(cnt, eps * peri, True)
        if len(approx) == 4:
            best_quad = approx.reshape(4, 2)
            break
    if best_quad is None:
        best_quad = cv2.boxPoints(cv2.minAreaRect(cnt))

    src = _order_quad_points(best_quad.astype("float32"))
    dst = np.array(
        [[0, 0], [CANON_W - 1, 0], [CANON_W - 1, CANON_H - 1], [0, CANON_H - 1]],
        dtype="float32",
    )
    matrix = cv2.getPerspectiveTransform(src, dst)
    warped = cv2.warpPerspective(gray, matrix, (CANON_W, CANON_H), flags=cv2.INTER_NEAREST)

    # Cek orientasi: area logo kiri-atas (x=89..310, y=141..346) lebih gelap daripada kanan-bawah
    tl_ink = float(np.mean(warped[120:360, 70:320] < 128))
    br_ink = float(np.mean(warped[2400:2650, 1700:1950] < 128))
    rotated_180 = False
    if br_ink > tl_ink + 0.10:
        warped = cv2.rotate(warped, cv2.ROTATE_180)
        rotated_180 = True

    return warped, {"corners": src.tolist(), "rotated_180": rotated_180}


def measure_bubble_fill(
    warped_inv: np.ndarray,
    cx: float,
    cy: float,
    r_inner: float = BUBBLE_INNER_RADIUS,
) -> float:
    """Hitung rasio piksel gelap (0.0-1.0) di dalam lingkaran gelembung."""
    h, w = warped_inv.shape
    x0 = max(0, int(round(cx - r_inner - 1)))
    y0 = max(0, int(round(cy - r_inner - 1)))
    x1 = min(w, int(round(cx + r_inner + 2)))
    y1 = min(h, int(round(cy + r_inner + 2)))
    patch = warped_inv[y0:y1, x0:x1]
    yy, xx = np.ogrid[y0:y1, x0:x1]
    mask = (xx - cx) ** 2 + (yy - cy) ** 2 <= r_inner ** 2
    if not np.any(mask):
        return 0.0
    return float(np.mean(patch[mask] > 0))


def _pick_group_marks(
    scores: Sequence[float],
    abs_thresh: float,
    contrast_min: float,
    borderline_thresh: float,
) -> tuple[list[int], list[int]]:
    """Tentukan indeks gelembung yang terisi dan yang meragukan dalam satu grup."""
    if not scores:
        return [], []
    median_val = float(np.median(scores))
    filled: list[int] = []
    borderline: list[int] = []
    for idx, val in enumerate(scores):
        contrast = val - median_val
        if val >= abs_thresh and contrast >= contrast_min:
            filled.append(idx)
        elif val >= borderline_thresh and contrast >= (contrast_min * 0.85):
            borderline.append(idx)
    return filled, borderline


def _draw_circle(
    canvas: np.ndarray,
    cx: float,
    cy: float,
    color: tuple[int, int, int],
    thickness: int = 4,
    radius: int = int(BUBBLE_OUTER_RADIUS) + 2,
) -> None:
    cv2.circle(canvas, (int(round(cx)), int(round(cy))), radius, color, thickness)


def _extract_nama(
    inv: np.ndarray,
    overlay: np.ndarray | None,
    abs_t: float,
    contrast_t: float,
    border_t: float,
    warnings: list[str],
) -> str:
    chars: list[str] = []
    for col_idx, cx in enumerate(NAMA_GRID.xs):
        scores = [measure_bubble_fill(inv, cx, cy) for cy in NAMA_GRID.ys]
        filled, borderline = _pick_group_marks(scores, abs_t, contrast_t, border_t)
        if len(filled) == 1:
            r_idx = filled[0]
            chars.append(NAMA_CHARS[r_idx])
            if overlay is not None:
                _draw_circle(overlay, cx, NAMA_GRID.ys[r_idx], (0, 180, 0))
        elif len(filled) > 1:
            # Pilih skor tertinggi sambil beri peringatan
            best_idx = max(filled, key=lambda i: scores[i])
            chars.append(NAMA_CHARS[best_idx])
            warnings.append(f"Nama kolom {col_idx + 1} terisi ganda")
            if overlay is not None:
                for r_idx in filled:
                    _draw_circle(overlay, cx, NAMA_GRID.ys[r_idx], (0, 0, 230))
        else:
            chars.append(" ")
            if borderline and overlay is not None:
                for r_idx in borderline:
                    _draw_circle(overlay, cx, NAMA_GRID.ys[r_idx], (0, 140, 255))
                warnings.append(f"Nama kolom {col_idx + 1} arsiran tipis/meragukan")

    nama = " ".join("".join(chars).split())
    if not nama:
        warnings.append("Nama peserta kosong")
    return nama


def _extract_nopes(
    inv: np.ndarray,
    overlay: np.ndarray | None,
    abs_t: float,
    contrast_t: float,
    border_t: float,
    warnings: list[str],
) -> str:
    digits: list[str] = []
    for col_idx, cx in enumerate(NOPES_GRID.xs):
        scores = [measure_bubble_fill(inv, cx, cy) for cy in NOPES_GRID.ys]
        filled, borderline = _pick_group_marks(scores, abs_t, contrast_t, border_t)
        if len(filled) == 1:
            r_idx = filled[0]
            digits.append(NOPES_DIGITS[r_idx])
            if overlay is not None:
                _draw_circle(overlay, cx, NOPES_GRID.ys[r_idx], (0, 180, 0))
        elif len(filled) > 1:
            best_idx = max(filled, key=lambda i: scores[i])
            digits.append(NOPES_DIGITS[best_idx])
            warnings.append(f"Nopes kolom {col_idx + 1} terisi ganda")
            if overlay is not None:
                for r_idx in filled:
                    _draw_circle(overlay, cx, NOPES_GRID.ys[r_idx], (0, 0, 230))
        else:
            digits.append("")
            if borderline:
                warnings.append(f"Nopes kolom {col_idx + 1} arsiran tipis/meragukan")
                if overlay is not None:
                    for r_idx in borderline:
                        _draw_circle(overlay, cx, NOPES_GRID.ys[r_idx], (0, 140, 255))

    # Hapus kolom kosong di akhir, namun tandai '_' jika ada kolom kosong di tengah
    while digits and digits[-1] == "":
        digits.pop()
    if any(d == "" for d in digits):
        warnings.append("Nomor peserta ada digit yang kosong")
    nopes = "".join(d if d else "_" for d in digits)
    if not nopes:
        warnings.append("Nomor peserta kosong")
    return nopes


def _extract_single_choice_group(
    inv: np.ndarray,
    overlay: np.ndarray | None,
    items: Sequence[tuple[str, float, float]],
    label_name: str,
    abs_t: float,
    contrast_t: float,
    border_t: float,
    warnings: list[str],
) -> str:
    scores = [measure_bubble_fill(inv, cx, cy) for _, cx, cy in items]
    filled, borderline = _pick_group_marks(scores, abs_t, contrast_t, border_t)
    if len(filled) == 1:
        idx = filled[0]
        if overlay is not None:
            _draw_circle(overlay, items[idx][1], items[idx][2], (0, 180, 0))
        return items[idx][0]
    if len(filled) > 1:
        picked = " / ".join(items[i][0] for i in filled)
        warnings.append(f"{label_name} terisi ganda ({picked})")
        if overlay is not None:
            for i in filled:
                _draw_circle(overlay, items[i][1], items[i][2], (0, 0, 230))
        return picked
    if borderline:
        warnings.append(f"{label_name} arsiran tipis/meragukan")
        if overlay is not None:
            for i in borderline:
                _draw_circle(overlay, items[i][1], items[i][2], (0, 140, 255))
    else:
        warnings.append(f"{label_name} belum diisi")
    return ""


def _extract_jawaban(
    inv: np.ndarray,
    overlay: np.ndarray | None,
    abs_t: float,
    contrast_t: float,
    border_t: float,
    warnings: list[str],
) -> list[str]:
    jawaban: list[str] = []
    double_nums: list[int] = []
    border_nums: list[int] = []

    for col in range(3):
        for row in range(20):
            q_num = col * 20 + row + 1
            cy = JAWABAN_GRID.ys[row]
            xs = [JAWABAN_GRID.xs[col * 5 + o] for o in range(5)]
            scores = [measure_bubble_fill(inv, cx, cy) for cx in xs]
            filled, borderline = _pick_group_marks(scores, abs_t, contrast_t, border_t)

            if len(filled) == 1:
                opt_idx = filled[0]
                jawaban.append(ANSWER_OPTIONS[opt_idx])
                if overlay is not None:
                    _draw_circle(overlay, xs[opt_idx], cy, (0, 180, 0))
            elif len(filled) > 1:
                ans = "/".join(ANSWER_OPTIONS[i] for i in filled)
                jawaban.append(ans)
                double_nums.append(q_num)
                if overlay is not None:
                    for i in filled:
                        _draw_circle(overlay, xs[i], cy, (0, 0, 230))
            else:
                jawaban.append("")
                if borderline:
                    border_nums.append(q_num)
                    if overlay is not None:
                        for i in borderline:
                            _draw_circle(overlay, xs[i], cy, (0, 140, 255))

    if double_nums:
        warnings.append(f"Jawaban ganda di no: {', '.join(map(str, double_nums))}")
    if border_nums:
        warnings.append(f"Arsiran tipis/meragukan di no: {', '.join(map(str, border_nums))}")
    return jawaban


def scan_ljk(
    image_bytes: bytes,
    filename: str = "",
    sensitivity: float = 1.0,
    render_overlay: bool = True,
) -> OMRResult:
    """Proses satu gambar LJK dan kembalikan hasil Nama, Nopes, Kelas, Mapel, Jawaban."""
    sens = max(0.65, min(1.40, float(sensitivity)))
    l_abs = LETTER_ABS_THRESHOLD / sens
    l_contrast = LETTER_CONTRAST_MIN / sens
    l_border = LETTER_BORDERLINE_THRESHOLD / sens

    d_abs = DOT_ABS_THRESHOLD / sens
    d_contrast = DOT_CONTRAST_MIN / sens
    d_border = DOT_BORDERLINE_THRESHOLD / sens

    try:
        gray = load_image_gray(image_bytes)
        warped, _ = detect_and_warp_frame(gray)
    except Exception as exc:
        return OMRResult(
            filename=filename,
            nama="",
            nopes="",
            kelas="",
            mapel="",
            jawaban=[""] * 60,
            terjawab=0,
            warnings=[f"Gagal memproses gambar: {exc}"],
            overlay_png=None,
            error=str(exc),
        )

    inv = _binarize_for_scan(warped)
    overlay = cv2.cvtColor(warped, cv2.COLOR_GRAY2BGR) if render_overlay else None
    warnings: list[str] = []

    nama = _extract_nama(inv, overlay, l_abs, l_contrast, l_border, warnings)
    nopes = _extract_nopes(inv, overlay, l_abs, l_contrast, l_border, warnings)

    kelas_items = [
        (label, KELAS_GRID.xs[0], KELAS_GRID.ys[idx])
        for idx, label in enumerate(KELAS_LABELS)
    ]
    kelas = _extract_single_choice_group(
        inv, overlay, kelas_items, "Kelas", d_abs, d_contrast, d_border, warnings
    )

    mapel_items = [
        (label, MAPEL_GRID.xs[col_idx], MAPEL_GRID.ys[row_idx])
        for col_idx, col_labels in enumerate(MAPEL_COLUMNS)
        for row_idx, label in enumerate(col_labels)
    ]
    mapel = _extract_single_choice_group(
        inv, overlay, mapel_items, "Mapel", d_abs, d_contrast, d_border, warnings
    )

    jawaban = _extract_jawaban(inv, overlay, l_abs, l_contrast, l_border, warnings)
    terjawab = sum(1 for ans in jawaban if ans != "")

    overlay_png: bytes | None = None
    if overlay is not None:
        # Resize agar ringan ditampilkan di web UI (lebar ~1020 px)
        resized = cv2.resize(overlay, (1020, 1390), interpolation=cv2.INTER_AREA)
        ok, buf = cv2.imencode(".png", resized)
        if ok:
            overlay_png = buf.tobytes()

    return OMRResult(
        filename=filename,
        nama=nama,
        nopes=nopes,
        kelas=kelas,
        mapel=mapel,
        jawaban=jawaban,
        terjawab=terjawab,
        warnings=warnings,
        overlay_png=overlay_png,
    )
