"""Paket mesin OMR LJK (MAI Amanatul Ummah)."""

from omr.engine import (
    CalibrationConfig,
    OMRResult,
    apply_manual_edits,
    compute_skew_angle,
    detect_and_warp_frame,
    detect_frame_corners,
    load_image_gray,
    measure_bubble_fill,
    render_corners_preview,
    render_grid_calibration_preview,
    scan_ljk,
)
from omr.phone_preprocess import binarize_phone_photo, is_binary_scan, normalize_illumination
from omr.quality import QualityIssue, QualityReport, assess_photo_quality
from omr.template_config import (
    ALL_MAPEL_LABELS,
    ANSWER_OPTIONS,
    CANON_H,
    CANON_W,
    DEFAULT_TEMPLATE_ID,
    KELAS_LABELS,
    LJKTemplate,
    MAPEL_COLUMNS,
    TEMPLATES,
    get_template,
)

__all__ = [
    "ALL_MAPEL_LABELS",
    "ANSWER_OPTIONS",
    "CANON_H",
    "CANON_W",
    "CalibrationConfig",
    "KELAS_LABELS",
    "MAPEL_COLUMNS",
    "OMRResult",
    "apply_manual_edits",
    "compute_skew_angle",
    "detect_and_warp_frame",
    "detect_frame_corners",
    "load_image_gray",
    "measure_bubble_fill",
    "render_corners_preview",
    "render_grid_calibration_preview",
    "scan_ljk",
]
