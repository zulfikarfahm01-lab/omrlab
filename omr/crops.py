"""Generator potongan gambar (crop) per area bermasalah untuk antrean 'Perlu dicek'."""

from __future__ import annotations

import re
from dataclasses import dataclass

import cv2
import numpy as np

from omr.engine import CalibrationConfig, OMRResult, detect_and_warp_frame, load_image_gray
from omr.template_config import DEFAULT_TEMPLATE_ID, get_template


@dataclass(frozen=True)
class ReviewItem:
    """Satu item meragukan yang perlu diverifikasi pengguna."""

    sheet_id: str
    filename: str
    kind: str  # "kelas", "mapel", "nama", "nopes", "jawaban"
    reason: str
    current_value: str
    question_num: int | None = None


def collect_review_items(
    sheet_id: str,
    res: OMRResult,
    num_key_questions: int | None = None,
) -> list[ReviewItem]:
    """Kumpulkan daftar item meragukan dari satu lembar (identitas, ganda, tipis, kosong)."""
    if res.error:
        return []

    items: list[ReviewItem] = []

    if not res.nama:
        items.append(ReviewItem(sheet_id, res.filename, "nama", "Nama peserta kosong", res.nama))
    if not res.nopes or "_" in res.nopes:
        items.append(
            ReviewItem(
                sheet_id,
                res.filename,
                "nopes",
                "Nomor peserta belum lengkap",
                res.nopes,
            )
        )
    if not res.kelas or "/" in res.kelas:
        items.append(
            ReviewItem(
                sheet_id,
                res.filename,
                "kelas",
                "Kelas ganda" if "/" in res.kelas else "Kelas belum diisi",
                res.kelas,
            )
        )
    if not res.mapel or "/" in res.mapel:
        items.append(
            ReviewItem(
                sheet_id,
                res.filename,
                "mapel",
                "Mapel ganda" if "/" in res.mapel else "Mapel belum diisi",
                res.mapel,
            )
        )

    # Kumpulkan nomor soal dari peringatan arsiran tipis
    borderline_qs: set[int] = set()
    for w in res.warnings:
        m = re.search(r"Arsiran tipis/meragukan di no:\s*([0-9,\s]+)", w)
        if m:
            for tok in m.group(1).split(","):
                if tok.strip().isdigit():
                    borderline_qs.add(int(tok.strip()))

    tpl = get_template(res.template_id)
    max_check = num_key_questions or (40 if res.terjawab <= 40 else tpl.total_questions)
    seen_q: set[int] = set()
    for q_num in range(1, min(tpl.total_questions, max_check) + 1):
        ans = res.jawaban[q_num - 1]
        if "/" in ans:
            seen_q.add(q_num)
            items.append(
                ReviewItem(sheet_id, res.filename, "jawaban", f"Soal {q_num} jawaban ganda", ans, q_num)
            )
        elif q_num in borderline_qs:
            seen_q.add(q_num)
            items.append(
                ReviewItem(
                    sheet_id, res.filename, "jawaban", f"Soal {q_num} arsiran tipis", ans, q_num
                )
            )
        elif not ans and num_key_questions is not None and q_num <= num_key_questions:
            seen_q.add(q_num)
            items.append(
                ReviewItem(sheet_id, res.filename, "jawaban", f"Soal {q_num} kosong", "", q_num)
            )

    return items


def render_review_crop_png(
    image_bytes: bytes,
    item: ReviewItem,
    calibration: CalibrationConfig | None = None,
    template_id: str = DEFAULT_TEMPLATE_ID,
) -> bytes:
    """Potong gambar LJK tepat di area yang bermasalah untuk ditampilkan di antrean verifikasi."""
    tpl = get_template(template_id)
    gray = load_image_gray(image_bytes)
    warped, _ = detect_and_warp_frame(gray, calibration=calibration, allow_fallback=True)
    bgr = cv2.cvtColor(warped, cv2.COLOR_GRAY2BGR)

    if item.kind in tpl.crop_boxes:
        y0, y1, x0, x1 = tpl.crop_boxes[item.kind]
        crop = bgr[y0:y1, x0:x1]
    elif item.kind == "jawaban" and item.question_num is not None:
        q = max(1, min(tpl.total_questions, item.question_num))
        col = (q - 1) // tpl.questions_per_col
        row = (q - 1) % tpl.questions_per_col
        n_opts = len(tpl.answer_options)
        cy = int(round(tpl.jawaban_grid.ys[row]))
        x0 = max(1020, int(round(tpl.jawaban_grid.xs[col * n_opts] - 105)))
        x1 = min(2020, int(round(tpl.jawaban_grid.xs[col * n_opts + n_opts - 1] + 45)))
        y0 = max(80, cy - 58)
        y1 = min(2300, cy + 58)
        cv2.rectangle(bgr, (x0 + 2, cy - 24), (x1 - 2, cy + 24), (0, 0, 220), 3)
        crop = bgr[y0:y1, x0:x1]
    else:
        crop = bgr

    ok, buf = cv2.imencode(".png", crop)
    return buf.tobytes() if ok else b""
