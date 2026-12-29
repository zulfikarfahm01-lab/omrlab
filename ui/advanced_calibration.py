"""Panel Pengaturan Lanjutan: Kalibrasi 4 Sudut & Kemiringan LJK."""

from __future__ import annotations

import numpy as np
import streamlit as st

from omr.engine import (
    CalibrationConfig,
    OMRResult,
    detect_and_warp_frame,
    detect_frame_corners,
    load_image_gray,
    render_corners_preview,
    render_grid_calibration_preview,
    scan_ljk,
)


from omr.template_config import DEFAULT_TEMPLATE_ID


def render_calibration_panel(
    sensitivity: float,
    rescan_fn,
    template_id: str = DEFAULT_TEMPLATE_ID,
) -> None:
    """Tampilkan panel kalibrasi 4 sudut & kemiringan di dalam Pengaturan Lanjutan."""
    raw_cache: dict[str, bytes] = st.session_state["raw_cache"]
    results_store: dict[str, OMRResult] = st.session_state["results"]

    if not raw_cache:
        st.info("Scan minimal satu lembar LJK terlebih dahulu untuk melakukan kalibrasi.")
        return

    key_labels = {
        (results_store[k].filename if k in results_store else k): k
        for k in raw_cache.keys()
    }
    sel_name = st.selectbox(
        "Pilih lembar untuk dikalibrasi",
        options=list(key_labels.keys()),
        key="calib_sheet_select",
    )
    chosen_key = key_labels[sel_name]
    img_bytes = raw_cache[chosen_key]

    gray = load_image_gray(img_bytes)
    img_h, img_w = gray.shape
    auto_corners, auto_skew, used_fallback = detect_frame_corners(gray, allow_fallback=True)

    corner_state_key = f"calib_corners_ui::{chosen_key}"
    saved_corners = st.session_state["sheet_calibrations"].get(chosen_key)
    if corner_state_key not in st.session_state:
        init_pts = (
            np.array(saved_corners, dtype="float32") if saved_corners is not None else auto_corners
        )
        st.session_state[corner_state_key] = [
            [float(round(p[0], 1)), float(round(p[1], 1))] for p in init_pts
        ]

    st.caption(
        f"Ukuran: `{img_w}×{img_h} px` · Kemiringan bingkai: `{auto_skew:+.2f}°` · "
        f"Deteksi: `{'Manual' if used_fallback else 'Otomatis'}`"
    )

    cur_pts = st.session_state[corner_state_key]
    corner_names = [
        ("Kiri-Atas (TL)", 0),
        ("Kanan-Atas (TR)", 1),
        ("Kanan-Bawah (BR)", 2),
        ("Kiri-Bawah (BL)", 3),
    ]
    new_pts: list[tuple[float, float]] = []
    for label, idx in corner_names:
        cx_col, cy_col = st.columns(2)
        with cx_col:
            px = st.number_input(
                f"{label} X",
                min_value=0.0,
                max_value=float(img_w),
                value=float(cur_pts[idx][0]),
                step=2.0,
                key=f"cx_{chosen_key}_{idx}",
            )
        with cy_col:
            py = st.number_input(
                f"{label} Y",
                min_value=0.0,
                max_value=float(img_h),
                value=float(cur_pts[idx][1]),
                step=2.0,
                key=f"cy_{chosen_key}_{idx}",
            )
        new_pts.append((px, py))

    gcal: CalibrationConfig = st.session_state["global_calibration"]
    rot_deg = st.slider(
        "Koreksi kemiringan global (°)",
        min_value=-5.0,
        max_value=5.0,
        value=float(gcal.rotation_deg),
        step=0.1,
    )
    ox, oy = st.columns(2)
    with ox:
        off_x = st.slider("Geser horizontal (px)", -40, 40, int(round(gcal.offset_x)), 1)
    with oy:
        off_y = st.slider("Geser vertikal (px)", -40, 40, int(round(gcal.offset_y)), 1)
    force_180 = st.checkbox("Putar 180°", value=bool(gcal.force_rotate_180))

    b1, b2 = st.columns(2)
    with b1:
        if st.button("Simpan 4 Sudut Lembar Ini", use_container_width=True):
            st.session_state["sheet_calibrations"][chosen_key] = (
                new_pts[0],
                new_pts[1],
                new_pts[2],
                new_pts[3],
            )
            st.session_state[corner_state_key] = [[p[0], p[1]] for p in new_pts]
            rescan_fn(sensitivity, only_key=chosen_key)
            st.success("4 sudut lembar disimpan.")
            st.rerun()
    with b2:
        if st.button("Terapkan Kemiringan Global", use_container_width=True):
            st.session_state["global_calibration"] = CalibrationConfig(
                rotation_deg=rot_deg,
                offset_x=float(off_x),
                offset_y=float(off_y),
                force_rotate_180=force_180,
            )
            rescan_fn(sensitivity)
            st.success("Kalibrasi global diterapkan.")
            st.rerun()

    preview_corners = np.array(new_pts, dtype="float32")
    preview_cfg = CalibrationConfig(
        custom_corners=(new_pts[0], new_pts[1], new_pts[2], new_pts[3]),
        rotation_deg=rot_deg,
        offset_x=float(off_x),
        offset_y=float(off_y),
        force_rotate_180=force_180,
    )
    warped_preview, _ = detect_and_warp_frame(gray, calibration=preview_cfg, allow_fallback=True)
    p1, p2 = st.columns(2)
    with p1:
        st.image(render_corners_preview(gray, preview_corners), caption="4 Sudut", use_container_width=True)
    with p2:
        st.image(
            render_grid_calibration_preview(warped_preview, template_id=template_id),
            caption="Overlay Grid",
            use_container_width=True,
        )
