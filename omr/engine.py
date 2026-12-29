"""Engine OMR untuk membaca LJK format MAI Amanatul Ummah dari gambar scan."""

from __future__ import annotations

import io
import math
from dataclasses import dataclass, field
from typing import Sequence

import cv2
import numpy as np
from PIL import Image, ImageOps

from omr.phone_preprocess import binarize_phone_photo, is_binary_scan
from omr.quality import assess_photo_quality
from omr.template_config import (
    BUBBLE_INNER_RADIUS,
    BUBBLE_OUTER_RADIUS,
    CANON_H,
    CANON_W,
    DEFAULT_TEMPLATE_ID,
    DOT_ABS_THRESHOLD,
    DOT_BORDERLINE_THRESHOLD,
    DOT_CONTRAST_MIN,
    LETTER_ABS_THRESHOLD,
    LETTER_BORDERLINE_THRESHOLD,
    LETTER_CONTRAST_MIN,
    LJKTemplate,
    get_template,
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
    manually_edited: bool = False
    template_id: str = DEFAULT_TEMPLATE_ID

    def to_dict(self) -> dict:
        """Konversi hasil ke dict siap ekspor JSON/CSV."""
        data = {
            "file": self.filename,
            "template_id": self.template_id,
            "nama": self.nama,
            "nopes": self.nopes,
            "kelas": self.kelas,
            "mapel": self.mapel,
            "terjawab": self.terjawab,
            "warnings": self.warnings,
            "manually_edited": self.manually_edited,
            "jawaban": {str(i + 1): ans for i, ans in enumerate(self.jawaban)},
        }
        if self.error:
            data["error"] = self.error
        return data


def apply_manual_edits(
    result: OMRResult,
    *,
    nama: str | None = None,
    nopes: str | None = None,
    kelas: str | None = None,
    mapel: str | None = None,
    jawaban_updates: dict[int, str] | None = None,
) -> OMRResult:
    """Terapkan koreksi manual user pada satu OMRResult dan hitung ulang status/warnings."""
    tpl = get_template(result.template_id)
    total_q = tpl.total_questions

    new_nama = result.nama if nama is None else " ".join(str(nama).strip().upper().split())
    new_nopes = result.nopes if nopes is None else str(nopes).strip()
    new_kelas = result.kelas if kelas is None else str(kelas).strip().upper()
    new_mapel = result.mapel if mapel is None else str(mapel).strip().upper()

    new_jawaban = list(result.jawaban)
    if len(new_jawaban) < total_q:
        new_jawaban.extend([""] * (total_q - len(new_jawaban)))

    if jawaban_updates:
        for q_num, raw_val in jawaban_updates.items():
            if 1 <= int(q_num) <= total_q:
                val = str(raw_val or "").strip().upper()
                if val in {"-", "NONE", "NAN"}:
                    val = ""
                new_jawaban[int(q_num) - 1] = val

    changed = (
        new_nama != result.nama
        or new_nopes != result.nopes
        or new_kelas != result.kelas
        or new_mapel != result.mapel
        or new_jawaban != result.jawaban
    )
    if not changed:
        return result

    new_warnings: list[str] = []
    if not new_nama:
        new_warnings.append("Nama peserta kosong")
    if not new_nopes:
        new_warnings.append("Nomor peserta kosong")
    elif "_" in new_nopes:
        new_warnings.append("Nomor peserta ada digit yang kosong")
    if not new_kelas:
        new_warnings.append("Kelas belum diisi")
    elif "/" in new_kelas:
        new_warnings.append(f"Kelas terisi ganda ({new_kelas})")
    if not new_mapel:
        new_warnings.append("Mapel belum diisi")
    elif "/" in new_mapel:
        new_warnings.append(f"Mapel terisi ganda ({new_mapel})")

    double_nums = [idx + 1 for idx, ans in enumerate(new_jawaban) if "/" in ans]
    if double_nums:
        new_warnings.append(f"Jawaban ganda di no: {', '.join(map(str, double_nums))}")

    return OMRResult(
        filename=result.filename,
        nama=new_nama,
        nopes=new_nopes,
        kelas=new_kelas,
        mapel=new_mapel,
        jawaban=new_jawaban,
        terjawab=sum(1 for ans in new_jawaban if ans != ""),
        warnings=new_warnings,
        overlay_png=result.overlay_png,
        error=None,
        manually_edited=True,
        template_id=result.template_id,
    )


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
    """Binarisasi: jalur 1-bit flatbed dipertahankan; foto HP pakai normalisasi cahaya + adaptif."""
    if is_binary_scan(gray):
        _, inv = cv2.threshold(gray, 128, 255, cv2.THRESH_BINARY_INV)
        return inv
    return binarize_phone_photo(gray)


@dataclass(frozen=True)
class CalibrationConfig:
    """Konfigurasi kalibrasi 4 sudut (per lembar) dan kemiringan/geser/skala (global)."""

    custom_corners: tuple[
        tuple[float, float],
        tuple[float, float],
        tuple[float, float],
        tuple[float, float],
    ] | None = None
    rotation_deg: float = 0.0
    offset_x: float = 0.0
    offset_y: float = 0.0
    scale_x: float = 1.0
    scale_y: float = 1.0
    force_rotate_180: bool = False

    def is_default(self) -> bool:
        return (
            self.custom_corners is None
            and abs(self.rotation_deg) < 1e-6
            and abs(self.offset_x) < 1e-6
            and abs(self.offset_y) < 1e-6
            and abs(self.scale_x - 1.0) < 1e-6
            and abs(self.scale_y - 1.0) < 1e-6
            and not self.force_rotate_180
        )


def compute_skew_angle(corners: np.ndarray) -> float:
    """Hitung sudut kemiringan rata-rata bingkai (derajat) dari 4 sudut [TL, TR, BR, BL]."""
    tl, tr, br, bl = corners[0], corners[1], corners[2], corners[3]
    top_ang = math.degrees(math.atan2(float(tr[1] - tl[1]), float(tr[0] - tl[0])))
    bot_ang = math.degrees(math.atan2(float(br[1] - bl[1]), float(br[0] - bl[0])))
    return round((top_ang + bot_ang) / 2.0, 2)


def detect_frame_corners(
    gray: np.ndarray,
    allow_fallback: bool = False,
) -> tuple[np.ndarray, float, bool]:
    """Deteksi 4 sudut bingkai terluar [TL, TR, BR, BL] dan sudut kemiringan (derajat)."""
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
    used_fallback = False
    best_quad = None

    if contours:
        cnt = max(contours, key=cv2.contourArea)
        area = cv2.contourArea(cnt)
        if area >= 0.40 * w * h:
            peri = cv2.arcLength(cnt, True)
            for eps in (0.01, 0.015, 0.02, 0.03, 0.04, 0.05):
                approx = cv2.approxPolyDP(cnt, eps * peri, True)
                if len(approx) == 4:
                    best_quad = approx.reshape(4, 2)
                    break
            if best_quad is None:
                best_quad = cv2.boxPoints(cv2.minAreaRect(cnt))
        elif not allow_fallback:
            raise ValueError(
                f"Bingkai luar LJK tidak terdeteksi utuh (area {area / (w * h):.1%} terlalu kecil)."
            )
    elif not allow_fallback:
        raise ValueError("Bingkai luar LJK tidak ditemukan pada gambar.")

    if best_quad is None:
        # Fallback ke kotak 5% margin agar user tetap bisa kalibrasi manual di UI
        used_fallback = True
        mx, my = w * 0.05, h * 0.05
        best_quad = np.array(
            [[mx, my], [w - mx, my], [w - mx, h - my], [mx, h - my]],
            dtype="float32",
        )

    src = _order_quad_points(best_quad.astype("float32"))
    return src, compute_skew_angle(src), used_fallback


def _apply_canonical_adjustment(
    warped: np.ndarray,
    cfg: CalibrationConfig,
) -> np.ndarray:
    """Terapkan koreksi kemiringan (rotasi), skala, dan geser pada kanvas kanonik."""
    if (
        abs(cfg.rotation_deg) < 1e-6
        and abs(cfg.offset_x) < 1e-6
        and abs(cfg.offset_y) < 1e-6
        and abs(cfg.scale_x - 1.0) < 1e-6
        and abs(cfg.scale_y - 1.0) < 1e-6
    ):
        return warped

    cx = CANON_W / 2.0
    cy = CANON_H / 2.0
    # Positif rotation_deg = putar searah jarum jam (lebih intuitif untuk koreksi miring)
    rad = math.radians(cfg.rotation_deg)
    cos_a = math.cos(rad)
    sin_a = math.sin(rad)

    a00 = cfg.scale_x * cos_a
    a01 = -cfg.scale_y * sin_a
    a10 = cfg.scale_x * sin_a
    a11 = cfg.scale_y * cos_a

    tx = cx + cfg.offset_x - (a00 * cx + a01 * cy)
    ty = cy + cfg.offset_y - (a10 * cx + a11 * cy)

    affine = np.array([[a00, a01, tx], [a10, a11, ty]], dtype="float32")
    return cv2.warpAffine(
        warped,
        affine,
        (CANON_W, CANON_H),
        flags=cv2.INTER_NEAREST,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=255,
    )


def detect_and_warp_frame(
    gray: np.ndarray,
    calibration: CalibrationConfig | None = None,
    allow_fallback: bool = False,
) -> tuple[np.ndarray, dict]:
    """Deteksi bingkai hitam terluar LJK (atau pakai 4 sudut kalibrasi) lalu perspective warp."""
    h, w = gray.shape
    cfg = calibration or CalibrationConfig()
    used_fallback = False

    if cfg.custom_corners is not None:
        src = _order_quad_points(np.array(cfg.custom_corners, dtype="float32"))
        skew_deg = compute_skew_angle(src)
    else:
        src, skew_deg, used_fallback = detect_frame_corners(gray, allow_fallback=allow_fallback)

    dst = np.array(
        [[0, 0], [CANON_W - 1, 0], [CANON_W - 1, CANON_H - 1], [0, CANON_H - 1]],
        dtype="float32",
    )
    matrix = cv2.getPerspectiveTransform(src, dst)
    warped = cv2.warpPerspective(
        gray,
        matrix,
        (CANON_W, CANON_H),
        flags=cv2.INTER_NEAREST,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=255,
    )

    # Cek orientasi otomatis hanya bila sudut tidak ditentukan manual & tidak dipaksa
    rotated_180 = False
    if cfg.force_rotate_180:
        warped = cv2.rotate(warped, cv2.ROTATE_180)
        rotated_180 = True
    elif cfg.custom_corners is None:
        tl_ink = float(np.mean(warped[120:360, 70:320] < 128))
        br_ink = float(np.mean(warped[2400:2650, 1700:1950] < 128))
        if br_ink > tl_ink + 0.10:
            warped = cv2.rotate(warped, cv2.ROTATE_180)
            rotated_180 = True

    warped = _apply_canonical_adjustment(warped, cfg)

    return warped, {
        "corners": src.tolist(),
        "skew_deg": skew_deg,
        "image_size": (w, h),
        "rotated_180": rotated_180,
        "used_fallback": used_fallback,
    }


def render_corners_preview(gray: np.ndarray, corners: np.ndarray) -> bytes:
    """Gambar 4 titik sudut [TL, TR, BR, BL] & garis bingkai pada gambar asli untuk kalibrasi."""
    canvas = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    pts = np.round(corners).astype(np.int32).reshape((-1, 1, 2))
    cv2.polylines(canvas, [pts], isClosed=True, color=(220, 140, 0), thickness=6)

    labels = [
        ("TL", (0, 0, 240)),
        ("TR", (0, 180, 0)),
        ("BR", (230, 80, 0)),
        ("BL", (0, 140, 255)),
    ]
    for (x, y), (lbl, color) in zip(corners, labels):
        ix, iy = int(round(float(x))), int(round(float(y)))
        cv2.circle(canvas, (ix, iy), 26, color, -1)
        cv2.circle(canvas, (ix, iy), 30, (255, 255, 255), 4)
        cv2.putText(
            canvas,
            lbl,
            (ix + 34, max(45, iy + 12)),
            cv2.FONT_HERSHEY_SIMPLEX,
            1.6,
            color,
            5,
            cv2.LINE_AA,
        )

    h, w = canvas.shape[:2]
    target_w = 900
    target_h = int(round(h * (target_w / w)))
    resized = cv2.resize(canvas, (target_w, target_h), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".png", resized)
    return buf.tobytes() if ok else b""


def render_grid_calibration_preview(
    warped: np.ndarray,
    template_id: str = DEFAULT_TEMPLATE_ID,
) -> bytes:
    """Gambar overlay seluruh lingkaran grid template pada gambar hasil warp untuk cek kesesuaian."""
    tpl = get_template(template_id)
    canvas = cv2.cvtColor(warped, cv2.COLOR_GRAY2BGR)
    r = int(round(tpl.bubble_outer_radius))
    color_grid = (200, 0, 200)  # Magenta tipis agar kontras dengan tinta hitam

    for cx in tpl.nama_grid.xs:
        for cy in tpl.nama_grid.ys:
            cv2.circle(canvas, (int(round(cx)), int(round(cy))), r, color_grid, 2)
    for cx in tpl.nopes_grid.xs:
        for cy in tpl.nopes_grid.ys:
            cv2.circle(canvas, (int(round(cx)), int(round(cy))), r, color_grid, 2)
    for cy in tpl.kelas_grid.ys:
        cv2.circle(canvas, (int(round(tpl.kelas_grid.xs[0])), int(round(cy))), r, color_grid, 2)
    for col_idx, col_labels in enumerate(tpl.mapel_columns):
        cx = tpl.mapel_grid.xs[col_idx]
        for row_idx in range(len(col_labels)):
            cv2.circle(canvas, (int(round(cx)), int(round(tpl.mapel_grid.ys[row_idx]))), r, color_grid, 2)
    for cx in tpl.jawaban_grid.xs:
        for cy in tpl.jawaban_grid.ys:
            cv2.circle(canvas, (int(round(cx)), int(round(cy))), r, color_grid, 2)

    resized = cv2.resize(
        canvas,
        (900, int(round(tpl.canon_h * (900 / tpl.canon_w)))),
        interpolation=cv2.INTER_AREA,
    )
    ok, buf = cv2.imencode(".png", resized)
    return buf.tobytes() if ok else b""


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
    tpl: LJKTemplate,
    abs_t: float,
    contrast_t: float,
    border_t: float,
    warnings: list[str],
) -> str:
    chars: list[str] = []
    for col_idx, cx in enumerate(tpl.nama_grid.xs):
        scores = [measure_bubble_fill(inv, cx, cy, tpl.bubble_inner_radius) for cy in tpl.nama_grid.ys]
        filled, borderline = _pick_group_marks(scores, abs_t, contrast_t, border_t)
        if len(filled) == 1:
            r_idx = filled[0]
            chars.append(tpl.nama_chars[r_idx])
            if overlay is not None:
                _draw_circle(overlay, cx, tpl.nama_grid.ys[r_idx], (0, 180, 0))
        elif len(filled) > 1:
            best_idx = max(filled, key=lambda i: scores[i])
            chars.append(tpl.nama_chars[best_idx])
            warnings.append(f"Nama kolom {col_idx + 1} terisi ganda")
            if overlay is not None:
                for r_idx in filled:
                    _draw_circle(overlay, cx, tpl.nama_grid.ys[r_idx], (0, 0, 230))
        else:
            chars.append(" ")
            if borderline and overlay is not None:
                for r_idx in borderline:
                    _draw_circle(overlay, cx, tpl.nama_grid.ys[r_idx], (0, 140, 255))
                warnings.append(f"Nama kolom {col_idx + 1} arsiran tipis/meragukan")

    nama = " ".join("".join(chars).split())
    if not nama:
        warnings.append("Nama peserta kosong")
    return nama


def _extract_nopes(
    inv: np.ndarray,
    overlay: np.ndarray | None,
    tpl: LJKTemplate,
    abs_t: float,
    contrast_t: float,
    border_t: float,
    warnings: list[str],
) -> str:
    digits: list[str] = []
    for col_idx, cx in enumerate(tpl.nopes_grid.xs):
        scores = [measure_bubble_fill(inv, cx, cy, tpl.bubble_inner_radius) for cy in tpl.nopes_grid.ys]
        filled, borderline = _pick_group_marks(scores, abs_t, contrast_t, border_t)
        if len(filled) == 1:
            r_idx = filled[0]
            digits.append(tpl.nopes_digits[r_idx])
            if overlay is not None:
                _draw_circle(overlay, cx, tpl.nopes_grid.ys[r_idx], (0, 180, 0))
        elif len(filled) > 1:
            best_idx = max(filled, key=lambda i: scores[i])
            digits.append(tpl.nopes_digits[best_idx])
            warnings.append(f"Nopes kolom {col_idx + 1} terisi ganda")
            if overlay is not None:
                for r_idx in filled:
                    _draw_circle(overlay, cx, tpl.nopes_grid.ys[r_idx], (0, 0, 230))
        else:
            digits.append("")
            if borderline:
                warnings.append(f"Nopes kolom {col_idx + 1} arsiran tipis/meragukan")
                if overlay is not None:
                    for r_idx in borderline:
                        _draw_circle(overlay, cx, tpl.nopes_grid.ys[r_idx], (0, 140, 255))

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
    tpl: LJKTemplate,
    abs_t: float,
    contrast_t: float,
    border_t: float,
    warnings: list[str],
) -> list[str]:
    jawaban: list[str] = []
    double_nums: list[int] = []
    border_nums: list[int] = []
    n_opts = len(tpl.answer_options)

    for col in range(tpl.num_answer_cols):
        for row in range(tpl.questions_per_col):
            q_num = col * tpl.questions_per_col + row + 1
            cy = tpl.jawaban_grid.ys[row]
            xs = [tpl.jawaban_grid.xs[col * n_opts + o] for o in range(n_opts)]
            scores = [measure_bubble_fill(inv, cx, cy, tpl.bubble_inner_radius) for cx in xs]
            filled, borderline = _pick_group_marks(scores, abs_t, contrast_t, border_t)

            if len(filled) == 1:
                opt_idx = filled[0]
                jawaban.append(tpl.answer_options[opt_idx])
                if overlay is not None:
                    _draw_circle(overlay, xs[opt_idx], cy, (0, 180, 0))
            elif len(filled) > 1:
                ans = "/".join(tpl.answer_options[i] for i in filled)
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
    calibration: CalibrationConfig | None = None,
    check_quality: bool = False,
    template_id: str = DEFAULT_TEMPLATE_ID,
) -> OMRResult:
    """Proses satu gambar LJK dan kembalikan hasil Nama, Nopes, Kelas, Mapel, Jawaban."""
    tpl = get_template(template_id)
    sens = max(0.65, min(1.40, float(sensitivity)))
    l_abs = tpl.letter_abs_threshold / sens
    l_contrast = tpl.letter_contrast_min / sens
    l_border = tpl.letter_borderline_threshold / sens

    n_abs = (tpl.nama_abs_threshold or tpl.letter_abs_threshold) / sens
    n_contrast = (tpl.nama_contrast_min or tpl.letter_contrast_min) / sens
    n_border = (tpl.nama_borderline_threshold or tpl.letter_borderline_threshold) / sens

    d_abs = tpl.dot_abs_threshold / sens
    d_contrast = tpl.dot_contrast_min / sens
    d_border = tpl.dot_borderline_threshold / sens

    try:
        gray = load_image_gray(image_bytes)
        if check_quality and (calibration is None or calibration.custom_corners is None):
            corners, _, used_fb = detect_frame_corners(gray, allow_fallback=True)
            q_report = assess_photo_quality(gray, frame_corners=corners, used_fallback_frame=used_fb)
            if not q_report.passed:
                return OMRResult(
                    filename=filename,
                    nama="",
                    nopes="",
                    kelas="",
                    mapel="",
                    jawaban=[""] * tpl.total_questions,
                    terjawab=0,
                    warnings=[f"{i.reason} {i.suggestion}" for i in q_report.issues],
                    overlay_png=None,
                    error=q_report.summary_text(),
                    template_id=tpl.template_id,
                )
        warped, _ = detect_and_warp_frame(gray, calibration=calibration)
    except Exception as exc:
        return OMRResult(
            filename=filename,
            nama="",
            nopes="",
            kelas="",
            mapel="",
            jawaban=[""] * tpl.total_questions,
            terjawab=0,
            warnings=[f"Gagal memproses gambar: {exc}"],
            overlay_png=None,
            error=str(exc),
            template_id=tpl.template_id,
        )

    inv = _binarize_for_scan(warped)
    overlay = cv2.cvtColor(warped, cv2.COLOR_GRAY2BGR) if render_overlay else None
    warnings: list[str] = []

    nama = _extract_nama(inv, overlay, tpl, n_abs, n_contrast, n_border, warnings)
    nopes = _extract_nopes(inv, overlay, tpl, l_abs, l_contrast, l_border, warnings)

    kelas_items = [
        (label, tpl.kelas_grid.xs[0], tpl.kelas_grid.ys[idx])
        for idx, label in enumerate(tpl.kelas_labels)
    ]
    kelas = _extract_single_choice_group(
        inv, overlay, kelas_items, "Kelas", d_abs, d_contrast, d_border, warnings
    )

    mapel_items = [
        (label, tpl.mapel_grid.xs[col_idx], tpl.mapel_grid.ys[row_idx])
        for col_idx, col_labels in enumerate(tpl.mapel_columns)
        for row_idx, label in enumerate(col_labels)
    ]
    mapel = _extract_single_choice_group(
        inv, overlay, mapel_items, "Mapel", d_abs, d_contrast, d_border, warnings
    )

    jawaban = _extract_jawaban(inv, overlay, tpl, l_abs, l_contrast, l_border, warnings)
    terjawab = sum(1 for ans in jawaban if ans != "")

    overlay_png: bytes | None = None
    if overlay is not None:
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
        template_id=tpl.template_id,
    )
