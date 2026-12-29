"""Unit test untuk praproses foto HP (anti-bayangan, miring, redup) & cek kualitas."""

from __future__ import annotations

import io
import os
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from omr.crops import collect_review_items, render_review_crop_png
from omr.engine import load_image_gray, scan_ljk
from omr.quality import assess_photo_quality

SAMPLES_DIR = Path(
    os.environ.get(
        "LJK_SAMPLES_DIR",
        r"C:\Users\Hype\.gemini\antigravity\brain\141ef849-d866-42e2-8a5d-e846d94e6a88\scratch\samples",
    )
)


def _encode_jpeg(gray: np.ndarray, quality: int = 88) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(gray, mode="L").save(buf, format="JPEG", quality=quality)
    return buf.getvalue()


def test_quality_rejects_bad_photos() -> None:
    # 1. Resolusi kecil
    small = np.full((600, 450), 200, dtype=np.uint8)
    rep_small = assess_photo_quality(small, frame_corners=None, used_fallback_frame=True)
    assert not rep_small.passed
    codes = {i.code for i in rep_small.issues}
    assert "low_resolution" in codes and "frame_not_found" in codes

    # 2. Terlalu gelap & buram
    dark = np.full((1400, 1050), 30, dtype=np.uint8)
    rep_dark = assess_photo_quality(
        dark,
        frame_corners=np.array([[50, 50], [1000, 50], [1000, 1350], [50, 1350]], dtype="float32"),
        used_fallback_frame=False,
    )
    assert not rep_dark.passed
    codes = {i.code for i in rep_dark.issues}
    assert "too_dark" in codes and "blurry" in codes

    # 3. Sudut terpotong tepi layar
    sharp = np.random.default_rng(42).integers(80, 210, size=(1400, 1050), dtype=np.uint8)
    rep_clip = assess_photo_quality(
        sharp,
        frame_corners=np.array([[0, 40], [1000, 40], [1000, 1350], [40, 1350]], dtype="float32"),
        used_fallback_frame=False,
    )
    assert not rep_clip.passed
    assert any(i.code == "corner_clipped" for i in rep_clip.issues)


def test_synthetic_phone_photo_shadow_and_tilt() -> None:
    sample_path = SAMPLES_DIR / "sample2.tif"
    if not sample_path.exists():
        print("SKIP: sample2.tif tidak tersedia untuk uji foto HP sintetis.")
        return

    orig_gray = load_image_gray(sample_path.read_bytes())
    h, w = orig_gray.shape

    # Simulasi foto HP: redup + bayangan diagonal kuat + perspektif miring + kompresi JPEG
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    shadow = 0.55 + 0.40 * (xx / w) * 0.6 + 0.40 * (yy / h) * 0.4
    shaded = np.clip(orig_gray.astype(np.float32) * shadow, 20, 235).astype(np.uint8)

    # Sedikit miring perspektif di atas latar meja abu-abu
    src = np.array([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]], dtype="float32")
    dst = np.array(
        [[60, 45], [w - 40, 85], [w - 75, h - 55], [35, h - 75]],
        dtype="float32",
    )
    M = cv2.getPerspectiveTransform(src, dst)
    phone_sim = cv2.warpPerspective(
        shaded, M, (w, h), borderMode=cv2.BORDER_CONSTANT, borderValue=140
    )
    jpeg_bytes = _encode_jpeg(phone_sim, quality=85)

    res = scan_ljk(jpeg_bytes, filename="sim_phone_shadow.jpg", check_quality=True)
    assert res.error is None, f"Foto HP simulasi seharusnya lolos: {res.error}"
    assert res.nama == "YARDAN GHIBTA M H", f"Nama salah: {res.nama}"
    assert res.nopes == "1115588167", f"Nopes salah: {res.nopes}"
    assert res.kelas == "ULA", f"Kelas salah: {res.kelas}"
    assert res.mapel == "HADIST", f"Mapel salah: {res.mapel}"
    assert res.terjawab == 40, f"Terjawab salah: {res.terjawab}"


def test_review_queue_and_crops() -> None:
    sample_path = SAMPLES_DIR / "sample5.tif"
    if not sample_path.exists():
        return
    raw = sample_path.read_bytes()
    res = scan_ljk(raw, filename="sample5.tif", render_overlay=False)
    items = collect_review_items("s5", res, num_key_questions=40)
    kinds = {i.kind for i in items}
    assert "kelas" in kinds  # sample5 kelas kosong
    assert "jawaban" in kinds  # sample5 jawaban ganda no 31 & 36
    for it in items[:2]:
        png = render_review_crop_png(raw, it)
        assert png[:8] == b"\x89PNG\r\n\x1a\n"


if __name__ == "__main__":
    test_quality_rejects_bad_photos()
    test_synthetic_phone_photo_shadow_and_tilt()
    test_review_queue_and_crops()
    print("All phone pipeline, quality, & crop queue tests passed!")
