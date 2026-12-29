"""Header penunjuk 3 langkah (1. Kunci -> 2. Scan -> 3. Hasil) & kartu status utama."""

from __future__ import annotations

import streamlit as st

STEPS = [
    ("keys", "1. Kunci"),
    ("scan", "2. Scan"),
    ("results", "3. Hasil"),
]


def render_stepper_and_status() -> str:
    """Tampilkan satu bar navigasi 3 langkah yang ringkas (horizontal di HP) & kartu status."""
    current = st.session_state.get("current_step", "keys")
    keys_count = len(st.session_state.get("answer_keys", []))
    sheets_count = len(st.session_state.get("results", {}))

    id_to_label = {}
    label_to_id = {}
    for step_id, base_label in STEPS:
        done = (step_id == "keys" and keys_count > 0) or (step_id == "scan" and sheets_count > 0)
        lbl = f"✓ {base_label}" if done and step_id != current else base_label
        id_to_label[step_id] = lbl
        label_to_id[lbl] = step_id

    chosen_lbl = st.segmented_control(
        "Alur kerja 3 langkah",
        options=list(id_to_label.values()),
        default=id_to_label[current],
        label_visibility="collapsed",
        width="stretch",
        key="main_stepper_control",
    )
    if chosen_lbl and chosen_lbl in label_to_id:
        new_step = label_to_id[chosen_lbl]
        if new_step != current:
            st.session_state["current_step"] = new_step
            st.rerun()

    # Kartu status utama (selalu tampil di HP maupun desktop)
    if keys_count == 0:
        st.markdown(
            '<div class="omr-card omr-card-warn">'
            "<strong>⚠ Belum ada kunci jawaban.</strong> "
            "Anda tetap bisa scan LJK dalam mode baca saja, atau buat kunci dulu agar nilai langsung terhitung."
            "</div>",
            unsafe_allow_html=True,
        )
        if current != "keys":
            if st.button("Buat Kunci Jawaban", key="cta_create_key_top", use_container_width=True):
                st.session_state["current_step"] = "keys"
                st.rerun()
    else:
        st.markdown(
            f'<div class="omr-card omr-card-ok">'
            f"<strong>✓ Siap koreksi:</strong> {keys_count} kunci tersimpan · {sheets_count} lembar LJK terscan."
            f"</div>",
            unsafe_allow_html=True,
        )

    return current


def render_empty_state_guide() -> None:
    """Panduan singkat untuk pengguna baru saat belum ada kunci maupun hasil scan."""
    st.markdown(
        """
        <div class="omr-guide-box">
          <strong>Cara cepat memakai aplikasi (kurang dari 2 menit):</strong>
          <ol style="margin: 0.4rem 0 0.6rem 1.2rem; padding: 0;">
            <li><strong>Siapkan Kunci:</strong> isi kunci jawaban lewat ketuk A–E, tempel teks, Excel, atau foto LJK kunci.</li>
            <li><strong>Scan LJK:</strong> foto lembar jawaban dengan kamera HP, unggah file scan, atau ambil dari Google Drive.</li>
            <li><strong>Cek & Unduh Hasil:</strong> periksa antrean "Perlu dicek", lalu unduh laporan Excel siap cetak.</li>
          </ol>
          <strong>Tips foto LJK dengan HP agar hasil akurat:</strong>
          <ul style="margin: 0.3rem 0 0 1.2rem; padding: 0;">
            <li>Letakkan LJK di permukaan datar dan terang (hindari bayangan HP menimpa kertas).</li>
            <li>Pastikan <strong>keempat sudut bingkai hitam</strong> terlihat utuh di dalam layar.</li>
            <li>Foto tegak lurus dari atas, tahan stabil agar tidak buram.</li>
          </ul>
        </div>
        """,
        unsafe_allow_html=True,
    )
