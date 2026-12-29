"""Entry point tipis aplikasi OMR Scanner LJK (alur 3 langkah mobile-first)."""

from __future__ import annotations

import streamlit as st

from integrations.auth import get_configured_access_code, verify_access_code
from omr.engine import CalibrationConfig, scan_ljk
from omr.template_config import DEFAULT_TEMPLATE_ID, TEMPLATES, get_template
from ui.advanced_calibration import render_calibration_panel
from ui.step_keys import render_keys_step
from ui.step_results import render_results_step
from ui.step_scan import render_scan_step
from ui.stepper import render_stepper_and_status
from ui.styles import PENCIL_PRESETS, inject_mobile_css

st.set_page_config(
    page_title="OMR Scanner LJK",
    page_icon="📝",
    layout="centered",
    initial_sidebar_state="collapsed",
)


def _init_session_state() -> None:
    defaults = {
        "auth_verified": False,
        "current_step": "keys",
        "answer_keys": [],
        "manual_key_map": {},
        "results": {},
        "raw_cache": {},
        "last_scanned_id": None,
        "pending_duplicates": [],
        "drive_url": "",
        "pencil_preset": "Normal",
        "template_id": DEFAULT_TEMPLATE_ID,
        "global_calibration": CalibrationConfig(),
        "sheet_calibrations": {},
        "phone_batch_counter": 0,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


def _effective_calibration(sheet_id: str) -> CalibrationConfig:
    gcal: CalibrationConfig = st.session_state["global_calibration"]
    sheet_corners = st.session_state["sheet_calibrations"].get(sheet_id)
    if sheet_corners is None:
        return gcal
    return CalibrationConfig(
        custom_corners=sheet_corners,
        rotation_deg=gcal.rotation_deg,
        offset_x=gcal.offset_x,
        offset_y=gcal.offset_y,
        scale_x=gcal.scale_x,
        scale_y=gcal.scale_y,
        force_rotate_180=gcal.force_rotate_180,
    )


def _rescan_cached(sensitivity: float, only_key: str | None = None) -> int:
    raw_cache: dict[str, bytes] = st.session_state["raw_cache"]
    results = st.session_state["results"]
    active_tpl = st.session_state.get("template_id", DEFAULT_TEMPLATE_ID)
    keys_to_scan = [only_key] if (only_key and only_key in raw_cache) else list(raw_cache.keys())
    for sid in keys_to_scan:
        fname = results[sid].filename if sid in results else sid
        results[sid] = scan_ljk(
            raw_cache[sid],
            filename=fname,
            sensitivity=sensitivity,
            calibration=_effective_calibration(sid),
            template_id=active_tpl,
        )
    return len(keys_to_scan)


def _render_access_gate() -> bool:
    """Tampilkan layar kode akses panitia bila dikonfigurasi di st.secrets."""
    expected_code = get_configured_access_code(st.secrets)
    if not expected_code:
        return True
    if st.session_state.get("auth_verified"):
        return True

    st.title("OMR Scanner LJK")
    st.markdown(
        '<p class="omr-subtitle">Masukkan kode akses panitia untuk membuka kunci jawaban dan hasil ujian.</p>',
        unsafe_allow_html=True,
    )
    with st.form("panitia_access_form"):
        submitted = st.text_input("Kode Akses Panitia", type="password", placeholder="Masukkan kode...")
        if st.form_submit_button("Masuk", type="primary", use_container_width=True):
            if verify_access_code(submitted, expected_code):
                st.session_state["auth_verified"] = True
                st.rerun()
            else:
                st.error("Kode akses tidak cocok. Periksa kembali dan coba lagi.")
    return False


def main() -> None:
    _init_session_state()
    inject_mobile_css()

    if not _render_access_gate():
        return

    st.title("OMR Scanner LJK")
    st.markdown(
        '<p class="omr-subtitle">Baca dan nilai lembar jawaban siswa langsung dari HP atau scanner.</p>',
        unsafe_allow_html=True,
    )

    tpl_ids = list(TEMPLATES.keys())
    cur_tpl_id = st.session_state.get("template_id", DEFAULT_TEMPLATE_ID)
    chosen_tpl_id = st.selectbox(
        "Format Kertas LJK",
        options=tpl_ids,
        index=tpl_ids.index(cur_tpl_id) if cur_tpl_id in tpl_ids else 0,
        format_func=lambda tid: TEMPLATES[tid].name,
        key="template_selector_main",
    )
    if chosen_tpl_id != cur_tpl_id:
        st.session_state["template_id"] = chosen_tpl_id
        st.rerun()
    active_tpl = get_template(chosen_tpl_id)

    sensitivity = PENCIL_PRESETS.get(st.session_state.get("pencil_preset", "Normal"), 1.00)
    current_step = render_stepper_and_status()

    if current_step == "keys":
        render_keys_step(sensitivity, template_id=chosen_tpl_id)
    elif current_step == "scan":
        render_scan_step(sensitivity, _effective_calibration, _rescan_cached, template_id=chosen_tpl_id)
    else:
        render_results_step(sensitivity, _rescan_cached, _effective_calibration)

    # Pengaturan lanjutan (tersembunyi rapi di bawah agar layar utama bersih)
    st.divider()
    with st.expander("Pengaturan lanjutan (Ketebalan pensil & kalibrasi sudut)"):
        preset = st.radio(
            "Kepekaan arsiran pensil",
            options=list(PENCIL_PRESETS.keys()),
            index=list(PENCIL_PRESETS.keys()).index(st.session_state.get("pencil_preset", "Normal")),
            horizontal=True,
            key="pencil_preset_radio",
        )
        if preset != st.session_state.get("pencil_preset"):
            st.session_state["pencil_preset"] = preset
            if st.session_state["raw_cache"]:
                _rescan_cached(PENCIL_PRESETS[preset])
                st.success(f"Kepekaan diubah ke **{preset}** dan lembar di-scan ulang.")
                st.rerun()

        st.caption(
            f"Format aktif: **{active_tpl.name}** "
            f"({active_tpl.total_questions} soal A–E, {len(active_tpl.all_mapel_labels)} mapel, "
            f"kelas {', '.join(active_tpl.kelas_labels)})."
        )
        if st.session_state["raw_cache"]:
            with st.expander("Kalibrasi 4 sudut & kemiringan"):
                render_calibration_panel(PENCIL_PRESETS[preset], _rescan_cached, template_id=chosen_tpl_id)


if __name__ == "__main__":
    main()
