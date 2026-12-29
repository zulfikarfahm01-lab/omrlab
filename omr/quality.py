"""Pengecekan kualitas foto HP sebelum dibaca OMR (buram, gelap, silau, sudut terpotong, resolusi)."""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from omr.phone_preprocess import is_binary_scan

MIN_SHORT_SIDE_PX = 900
MIN_BLUR_LAPLACIAN_VAR = 45.0
MIN_BRIGHTNESS_MEAN = 65.0
MAX_BRIGHTNESS_MEAN = 246.0


@dataclass(frozen=True)
class QualityIssue:
    code: str
    reason: str
    suggestion: str


@dataclass(frozen=True)
class QualityReport:
    passed: bool
    issues: list[QualityIssue] = field(default_factory=list)
    metrics: dict[str, float] = field(default_factory=dict)

    def summary_text(self) -> str:
        return " ".join(f"{i.reason} {i.suggestion}" for i in self.issues)


def assess_photo_quality(
    gray: np.ndarray,
    frame_corners: np.ndarray | None = None,
    used_fallback_frame: bool = False,
) -> QualityReport:
    """Evaluasi kualitas foto HP sebelum dibaca OMR."""
    h, w = gray.shape
    short_side = min(h, w)
    issues: list[QualityIssue] = []

    # 1. Resolusi minimum
    if short_side < MIN_SHORT_SIDE_PX:
        issues.append(
            QualityIssue(
                code="low_resolution",
                reason=f"Resolusi foto terlalu kecil ({w}×{h} px).",
                suggestion="Gunakan kamera bawaan HP atau kirim foto asli (jangan foto kompresi chat).",
            )
        )

    binary = is_binary_scan(gray)
    mean_luma = float(np.mean(gray))
    glare_ratio = float(np.mean(gray >= 252))
    p10 = float(np.percentile(gray, 10))
    p90 = float(np.percentile(gray, 90))

    # Hitung ketajaman (Laplacian variance) pada ukuran ternormalisasi agar konsisten lintas resolusi
    scale = 1000.0 / max(h, w)
    resized = (
        cv2.resize(gray, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
        if scale < 1.0
        else gray
    )
    blur_var = float(cv2.Laplacian(resized, cv2.CV_64F).var())

    if not binary:
        # 2. Buram
        if blur_var < MIN_BLUR_LAPLACIAN_VAR:
            issues.append(
                QualityIssue(
                    code="blurry",
                    reason="Foto terlihat buram.",
                    suggestion="Tahan HP lebih stabil dan ketuk layar untuk fokus sebelum memotret.",
                )
            )
        # 3. Terlalu gelap
        if mean_luma < MIN_BRIGHTNESS_MEAN:
            issues.append(
                QualityIssue(
                    code="too_dark",
                    reason="Foto terlalu gelap.",
                    suggestion="Pindah ke tempat yang lebih terang atau nyalakan lampu ruangan.",
                )
            )
        # 4. Silau / overexposed (kontras hilang karena cahaya terlalu kuat)
        if mean_luma > MAX_BRIGHTNESS_MEAN or (glare_ratio > 0.45 and (p90 - p10) < 40.0):
            issues.append(
                QualityIssue(
                    code="glare",
                    reason="Foto terlalu silau atau terkena pantulan lampu.",
                    suggestion="Matikan flash dan miringkan sedikit HP agar cahaya tidak memantul di kertas.",
                )
            )

    # 5. Sudut bingkai terpotong / tidak ditemukan
    if used_fallback_frame or frame_corners is None:
        issues.append(
            QualityIssue(
                code="frame_not_found",
                reason="Bingkai hitam LJK tidak terlihat utuh.",
                suggestion="Mundurkan kamera sedikit agar keempat sudut bingkai hitam masuk semua ke layar.",
            )
        )
    else:
        margin_px = 4.0
        clipped = False
        for x, y in frame_corners:
            if x < margin_px or y < margin_px or x > (w - margin_px) or y > (h - margin_px):
                clipped = True
                break
        if clipped:
            issues.append(
                QualityIssue(
                    code="corner_clipped",
                    reason="Salah satu sudut bingkai LJK terpotong tepi layar.",
                    suggestion="Mundurkan kamera sedikit agar seluruh bingkai hitam terlihat dengan jarak tepi.",
                )
            )

    metrics = {
        "width": float(w),
        "height": float(h),
        "blur_var": round(blur_var, 1),
        "mean_luma": round(mean_luma, 1),
        "glare_ratio": round(glare_ratio, 3),
    }
    return QualityReport(passed=len(issues) == 0, issues=issues, metrics=metrics)
