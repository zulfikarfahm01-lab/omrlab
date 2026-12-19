"""Aplikasi Web OMR Scanner LJK (Streamlit) dengan integrasi Google Drive & Koreksi Jawaban."""

from __future__ import annotations

import io
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Iterable

import pandas as pd
import streamlit as st

from gdrive_loader import DriveFile, download_public_file, list_public_folder_files
from grading import (
    VALID_OPTIONS,
    GradeResult,
    ScoringConfig,
    build_item_analysis,
    build_key_template_excel,
    grade_sheet,
    normalize_answer_key,
    parse_answer_key_file,
    parse_text_key,
)
from omr_engine import OMRResult, scan_ljk

DEFAULT_DRIVE_URL = (
    "https://drive.google.com/drive/folders/1lIxUqmhfREj8vc9ZUhif6ro0jDMeWrtM?usp=drive_link"
)

st.set_page_config(
    page_title="OMR Scanner LJK",
    page_icon="📝",
    layout="wide",
    initial_sidebar_state="expanded",
)


def _init_state() -> None:
    if "drive_url" not in st.session_state:
        st.session_state["drive_url"] = DEFAULT_DRIVE_URL
    if "results" not in st.session_state:
        st.session_state["results"] = {}
    if "raw_cache" not in st.session_state:
        st.session_state["raw_cache"] = {}
    if "last_sync_info" not in st.session_state:
        st.session_state["last_sync_info"] = ""
    if "answer_key" not in st.session_state:
        st.session_state["answer_key"] = {}
    if "answer_key_source" not in st.session_state:
        st.session_state["answer_key_source"] = ""
    if "scoring_config" not in st.session_state:
        st.session_state["scoring_config"] = ScoringConfig()


def _process_drive_batch(
    files: list[DriveFile],
    sensitivity: float,
    force_rescan: bool = False,
) -> tuple[int, int]:
    """Unduh (jika belum ada di cache) dan scan file dari Google Drive."""
    results: dict[str, OMRResult] = st.session_state["results"]
    raw_cache: dict[str, bytes] = st.session_state["raw_cache"]

    targets = [
        f
        for f in files
        if force_rescan or f"gdrive:{f.file_id}" not in results
    ]
    if not targets:
        return 0, 0

    progress = st.progress(0.0, text=f"Memproses {len(targets)} file LJK...")
    to_download = [f for f in targets if f"gdrive:{f.file_id}" not in raw_cache]

    if to_download:
        done_dl = 0
        with ThreadPoolExecutor(max_workers=3) as pool:
            future_map = {
                pool.submit(download_public_file, f.file_id): f for f in to_download
            }
            for fut in as_completed(future_map):
                df = future_map[fut]
                key = f"gdrive:{df.file_id}"
                try:
                    raw_cache[key] = fut.result()
                except Exception as exc:
                    results[key] = OMRResult(
                        filename=df.name,
                        nama="",
                        nopes="",
                        kelas="",
                        mapel="",
                        jawaban=[""] * 60,
                        terjawab=0,
                        warnings=[f"Gagal unduh: {exc}"],
                        error=str(exc),
                    )
                done_dl += 1
                progress.progress(
                    min(0.6, 0.6 * done_dl / len(to_download)),
                    text=f"Mengunduh dari Google Drive ({done_dl}/{len(to_download)})...",
                )

    scanned_ok = 0
    scanned_err = 0
    for idx, df in enumerate(targets, start=1):
        key = f"gdrive:{df.file_id}"
        if key in raw_cache:
            res = scan_ljk(raw_cache[key], filename=df.name, sensitivity=sensitivity)
            results[key] = res
            if res.error:
                scanned_err += 1
            else:
                scanned_ok += 1
        else:
            scanned_err += 1
        progress.progress(
            0.6 + 0.4 * idx / len(targets),
            text=f"Membaca OMR ({idx}/{len(targets)}): {df.name}",
        )

    progress.empty()
    return scanned_ok, scanned_err


def _rescan_cached(sensitivity: float) -> int:
    """Scan ulang seluruh file yang sudah ada di cache lokal dengan sensitivitas baru."""
    raw_cache: dict[str, bytes] = st.session_state["raw_cache"]
    results: dict[str, OMRResult] = st.session_state["results"]
    if not raw_cache:
        return 0
    for key, raw_bytes in raw_cache.items():
        fname = results[key].filename if key in results else key
        results[key] = scan_ljk(raw_bytes, filename=fname, sensitivity=sensitivity)
    return len(raw_cache)


def _determine_question_count(
    items: Iterable[OMRResult],
    mode: str,
    answer_key: dict[int, str],
) -> int:
    if mode == "40 Soal":
        return 40
    if mode == "50 Soal":
        return 50
    if mode == "60 Soal":
        return 60
    max_q = max(answer_key.keys(), default=40)
    max_q = max(40, max_q)
    for r in items:
        for idx in range(59, -1, -1):
            if r.jawaban[idx] != "":
                max_q = max(max_q, idx + 1)
                break
    return max_q


def _build_dataframe(
    items: list[OMRResult],
    max_q: int,
    grades: dict[str, GradeResult] | None = None,
) -> pd.DataFrame:
    rows = []
    for r in items:
        row: dict[str, object] = {
            "File": r.filename,
            "Nama": r.nama,
            "No. Peserta": r.nopes,
            "Kelas": r.kelas,
            "Mapel": r.mapel,
            "Terjawab": r.terjawab,
        }
        if grades and r.filename in grades:
            g = grades[r.filename]
            row["Benar"] = g.benar
            row["Salah"] = g.salah
            row["Kosong"] = g.kosong
            row["Nilai"] = g.nilai
        for q_idx in range(max_q):
            row[str(q_idx + 1)] = r.jawaban[q_idx]
        row["Catatan"] = "; ".join(r.warnings) if r.warnings else "OK"
        rows.append(row)
    return pd.DataFrame(rows)


def _df_to_excel_bytes(
    df: pd.DataFrame,
    analysis_df: pd.DataFrame | None = None,
) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        sheet_name = "Hasil_Koreksi" if analysis_df is not None else "Hasil_OMR"
        df.to_excel(writer, index=False, sheet_name=sheet_name)
        if analysis_df is not None and not analysis_df.empty:
            analysis_df.to_excel(writer, index=False, sheet_name="Analisis_Soal")
    return buf.getvalue()


def _render_sidebar() -> tuple[float, str]:
    with st.sidebar:
        st.header("Pengaturan OMR")
        sensitivity = st.slider(
            "Sensitivitas Deteksi Pensil",
            min_value=0.75,
            max_value=1.25,
            value=1.00,
            step=0.05,
            help=(
                "Naikkan (>1.00) jika banyak arsiran pensil tipis tidak terbaca. "
                "Turunkan (<1.00) jika coretan ringan ikut terbaca."
            ),
        )
        question_mode = st.selectbox(
            "Jumlah Soal di Tabel",
            options=["Otomatis (sesuai terisi)", "40 Soal", "50 Soal", "60 Soal"],
            index=0,
        )
        if st.session_state["raw_cache"]:
            if st.button("Terapkan Sensitivitas ke Hasil", use_container_width=True):
                count = _rescan_cached(sensitivity)
                st.success(f"{count} LJK di-scan ulang.")

        st.divider()
        active_key: dict[int, str] = st.session_state["answer_key"]
        if active_key:
            st.success(f"Kunci aktif: **{len(active_key)} soal**")
        else:
            st.info("Kunci jawaban belum diupload (mode baca OMR saja).")

        st.divider()
        st.subheader("Format LJK Didukung")
        st.caption(
            "LJK OMR **MAI Amanatul Ummah** (60 soal A–E, Nama 20 kolom, "
            "No. Peserta 10 digit, Kelas, dan 28 Mata Ujian).\n\n"
            "Ekstensi gambar: `.tif`, `.tiff`, `.png`, `.jpg`, `.jpeg`."
        )
    return sensitivity, question_mode


def _sync_drive_once(drive_url: str, sensitivity: float, force_rescan: bool = False) -> None:
    try:
        files = list_public_folder_files(drive_url)
    except Exception as exc:
        st.error(str(exc))
        return

    if not files:
        st.warning("Tidak ditemukan file gambar LJK di folder Google Drive tersebut.")
        return

    ok_cnt, err_cnt = _process_drive_batch(
        files, sensitivity=sensitivity, force_rescan=force_rescan
    )
    existing_cnt = sum(
        1 for f in files if f"gdrive:{f.file_id}" in st.session_state["results"]
    )
    if ok_cnt == 0 and err_cnt == 0:
        st.session_state["last_sync_info"] = (
            f"Folder berisi {len(files)} file — belum ada file baru ({existing_cnt} sudah terscan)."
        )
    else:
        st.session_state["last_sync_info"] = (
            f"Selesai memproses {ok_cnt} file baru ({err_cnt} gagal) dari total {len(files)} file."
        )


def _render_answer_key_tab(sensitivity: float) -> None:
    st.markdown(
        "Upload file kunci jawaban untuk mengaktifkan **koreksi & penilaian otomatis** "
        "pada seluruh LJK yang sudah atau akan di-scan."
    )

    col_up, col_tpl = st.columns([2.2, 1.0])
    with col_up:
        key_file = st.file_uploader(
            "Upload File Kunci Jawaban (.xlsx, .csv, .txt, .json)",
            type=["xlsx", "xls", "csv", "txt", "json"],
            key="key_file_uploader",
            help="Format Excel/CSV: kolom 'No' dan 'Kunci' (A–E), atau 1 baris mendatar 1..60.",
        )
        if key_file is not None:
            if st.button("Muat Kunci dari File", type="primary"):
                try:
                    parsed = parse_answer_key_file(key_file.getvalue(), key_file.name)
                    if not parsed:
                        st.error("Tidak ada kunci jawaban valid (A–E) yang terbaca dari file.")
                    else:
                        st.session_state["answer_key"] = parsed
                        st.session_state["answer_key_source"] = f"File: {key_file.name}"
                        st.success(f"Berhasil memuat {len(parsed)} kunci jawaban dari {key_file.name}.")
                except Exception as exc:
                    st.error(f"Gagal membaca file kunci: {exc}")

    with col_tpl:
        st.markdown("**Butuh format Excel?**")
        tpl_n = st.selectbox(
            "Jumlah soal template",
            options=[40, 50, 60],
            index=0,
            key="tpl_num_q",
        )
        st.download_button(
            f"Download Template ({tpl_n} Soal)",
            data=build_key_template_excel(tpl_n),
            file_name=f"template_kunci_{tpl_n}_soal.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
        )

    with st.expander("Alternatif: Scan Gambar LJK Kunci Master atau Tempel Teks"):
        alt_c1, alt_c2 = st.columns(2)
        with alt_c1:
            master_img = st.file_uploader(
                "Upload 1 gambar scan LJK kunci jawaban",
                type=["tif", "tiff", "png", "jpg", "jpeg"],
                key="master_ljk_key_uploader",
            )
            if master_img is not None and st.button("Baca Kunci dari Gambar LJK"):
                res = scan_ljk(
                    master_img.getvalue(),
                    filename=master_img.name,
                    sensitivity=sensitivity,
                    render_overlay=False,
                )
                if res.error:
                    st.error(f"Gagal membaca gambar LJK kunci: {res.error}")
                else:
                    extracted = normalize_answer_key(
                        {
                            idx + 1: ans
                            for idx, ans in enumerate(res.jawaban)
                            if ans in VALID_OPTIONS
                        }
                    )
                    if not extracted:
                        st.warning("Tidak ditemukan gelembung jawaban tunggal pada gambar tersebut.")
                    else:
                        st.session_state["answer_key"] = extracted
                        st.session_state["answer_key_source"] = f"Scan LJK: {master_img.name}"
                        st.success(f"Berhasil mengambil {len(extracted)} kunci dari {master_img.name}.")

        with alt_c2:
            raw_text = st.text_area(
                "Tempel teks kunci (contoh: 'ABCD...' atau '1. A' per baris)",
                height=110,
                placeholder="Contoh:\n1. A\n2. B\n3. C\natau: ABCDEABCDE...",
            )
            if st.button("Muat Kunci dari Teks"):
                try:
                    parsed = parse_text_key(raw_text)
                    st.session_state["answer_key"] = parsed
                    st.session_state["answer_key_source"] = "Input Teks Manual"
                    st.success(f"Berhasil memuat {len(parsed)} kunci jawaban dari teks.")
                except Exception as exc:
                    st.error(str(exc))

    # Pengaturan Skema Penilaian
    st.divider()
    st.subheader("Skema Penilaian")
    cur_cfg: ScoringConfig = st.session_state["scoring_config"]
    mode_label = st.radio(
        "Pilih metode perhitungan nilai",
        options=["Skala 0–100 (Otomatis)", "Skor Custom (Benar / Salah / Kosong)"],
        index=0 if cur_cfg.mode == "scale_100" else 1,
        horizontal=True,
    )
    if mode_label.startswith("Skala"):
        st.session_state["scoring_config"] = ScoringConfig(mode="scale_100")
        st.caption("Rumus: `Nilai = (Jumlah Benar / Jumlah Soal Kunci) × 100`")
    else:
        sc1, sc2, sc3 = st.columns(3)
        with sc1:
            p_benar = st.number_input("Poin Benar", value=float(cur_cfg.correct_points), step=0.5)
        with sc2:
            p_salah = st.number_input("Poin Salah", value=float(cur_cfg.wrong_points), step=0.5)
        with sc3:
            p_kosong = st.number_input("Poin Kosong", value=float(cur_cfg.blank_points), step=0.5)
        st.session_state["scoring_config"] = ScoringConfig(
            mode="custom",
            correct_points=p_benar,
            wrong_points=p_salah,
            blank_points=p_kosong,
        )

    # Pratinjau & Editor Kunci Jawaban Aktif
    active_key: dict[int, str] = st.session_state["answer_key"]
    if active_key:
        st.divider()
        hdr1, hdr2 = st.columns([3, 1])
        with hdr1:
            src_info = st.session_state.get("answer_key_source", "")
            st.subheader(f"Kunci Jawaban Aktif ({len(active_key)} Soal)")
            if src_info:
                st.caption(f"Sumber: {src_info}")
        with hdr2:
            if st.button("Hapus Kunci Jawaban", use_container_width=True):
                st.session_state["answer_key"] = {}
                st.session_state["answer_key_source"] = ""
                st.rerun()

        edit_df = pd.DataFrame(
            [{"No": k, "Kunci": v} for k, v in sorted(active_key.items())]
        )
        edited = st.data_editor(
            edit_df,
            hide_index=True,
            use_container_width=True,
            height=260,
            column_config={
                "No": st.column_config.NumberColumn("No", min_value=1, max_value=60, step=1),
                "Kunci": st.column_config.SelectboxColumn(
                    "Kunci", options=["A", "B", "C", "D", "E"], required=True
                ),
            },
            num_rows="dynamic",
            key="answer_key_editor",
        )
        if st.button("Simpan Perubahan Kunci"):
            new_raw: dict[int, str] = {}
            for _, row in edited.iterrows():
                if pd.notna(row["No"]) and pd.notna(row["Kunci"]):
                    new_raw[int(row["No"])] = str(row["Kunci"])
            st.session_state["answer_key"] = normalize_answer_key(new_raw)
            st.session_state["answer_key_source"] = "Diedit di Aplikasi"
            st.success(f"Kunci jawaban diperbarui ({len(st.session_state['answer_key'])} soal).")
            st.rerun()


def main() -> None:
    _init_state()
    sensitivity, question_mode = _render_sidebar()

    st.title("OMR Scanner LJK")
    st.caption(
        "Baca otomatis **Nama**, **Nomor Peserta**, **Kelas**, **Mapel**, dan **Jawaban** "
        "dari hasil scan LJK — lengkap dengan **Upload Kunci Jawaban & Koreksi Otomatis**."
    )

    tab_drive, tab_upload, tab_key = st.tabs(
        ["Google Drive (Utama)", "Upload Manual (Fallback)", "Kunci Jawaban & Koreksi"]
    )

    with tab_drive:
        drive_url = st.text_input(
            "URL atau ID Folder Google Drive Publik",
            key="drive_url",
            placeholder="https://drive.google.com/drive/folders/...",
            help="Pastikan folder Google Drive diset ke 'Anyone with the link' (Pelihat).",
        )

        col_b1, col_b2, col_b3 = st.columns([2, 1.5, 1.2])
        with col_b1:
            scan_new_btn = st.button(
                "Scan Folder / Cek File Baru",
                type="primary",
                use_container_width=True,
            )
        with col_b2:
            rescan_all_btn = st.button(
                "Scan Ulang Semua",
                use_container_width=True,
            )
        with col_b3:
            clear_btn = st.button(
                "Bersihkan Hasil",
                use_container_width=True,
            )

        col_auto1, col_auto2 = st.columns([1.5, 2])
        with col_auto1:
            auto_poll = st.toggle("Auto-Cek File Baru", value=False)
        with col_auto2:
            poll_label = st.selectbox(
                "Interval pengecekan",
                options=["15 detik", "30 detik", "60 detik"],
                index=1,
                disabled=not auto_poll,
                label_visibility="collapsed",
            )
        poll_seconds = int(poll_label.split()[0])

        if clear_btn:
            st.session_state["results"] = {}
            st.session_state["raw_cache"] = {}
            st.session_state["last_sync_info"] = "Hasil dibersihkan."
            st.rerun()

        if scan_new_btn:
            _sync_drive_once(drive_url, sensitivity, force_rescan=False)
        elif rescan_all_btn:
            _sync_drive_once(drive_url, sensitivity, force_rescan=True)

        if auto_poll:
            @st.fragment(run_every=poll_seconds)
            def _auto_check_fragment() -> None:
                _sync_drive_once(
                    st.session_state.get("drive_url", ""),
                    sensitivity,
                    force_rescan=False,
                )
                st.caption(
                    f"Auto-cek aktif setiap {poll_seconds} detik. "
                    f"{st.session_state.get('last_sync_info', '')}"
                )

            _auto_check_fragment()
        elif st.session_state["last_sync_info"]:
            st.info(st.session_state["last_sync_info"])

    with tab_upload:
        uploaded = st.file_uploader(
            "Pilih satu atau beberapa file hasil scan LJK",
            type=["tif", "tiff", "png", "jpg", "jpeg", "bmp", "webp"],
            accept_multiple_files=True,
        )
        if uploaded:
            if st.button("Proses File yang Diupload", type="primary"):
                prog = st.progress(0.0, text="Memproses file upload...")
                for idx, uf in enumerate(uploaded, start=1):
                    raw_bytes = uf.getvalue()
                    key = f"upload:{uf.name}:{len(raw_bytes)}"
                    st.session_state["raw_cache"][key] = raw_bytes
                    st.session_state["results"][key] = scan_ljk(
                        raw_bytes, filename=uf.name, sensitivity=sensitivity
                    )
                    prog.progress(idx / len(uploaded), text=f"Membaca: {uf.name}")
                prog.empty()
                st.success(f"Berhasil memproses {len(uploaded)} file.")

    with tab_key:
        _render_answer_key_tab(sensitivity)

    # Tampilkan hasil scan & koreksi
    all_results: list[OMRResult] = list(st.session_state["results"].values())
    if not all_results:
        return

    active_key: dict[int, str] = st.session_state["answer_key"]
    scoring_cfg: ScoringConfig = st.session_state["scoring_config"]
    has_key = bool(active_key)

    st.divider()
    st.subheader("Hasil Pembacaan & Koreksi LJK" if has_key else "Hasil Pembacaan LJK")

    # Filter cepat
    f_col1, f_col2 = st.columns(2)
    kelas_options = ["Semua"] + sorted({r.kelas for r in all_results if r.kelas})
    mapel_options = ["Semua"] + sorted({r.mapel for r in all_results if r.mapel})
    with f_col1:
        selected_kelas = st.selectbox("Filter Kelas", options=kelas_options)
    with f_col2:
        selected_mapel = st.selectbox("Filter Mapel", options=mapel_options)

    filtered = [
        r
        for r in all_results
        if (selected_kelas == "Semua" or r.kelas == selected_kelas)
        and (selected_mapel == "Semua" or r.mapel == selected_mapel)
    ]

    grades_map: dict[str, GradeResult] = {}
    if has_key:
        for r in filtered:
            grades_map[r.filename] = grade_sheet(r, active_key, scoring_cfg)

    clean_count = sum(1 for r in filtered if not r.warnings and not r.error)
    warn_count = len(filtered) - clean_count

    if has_key and grades_map:
        scores = [g.nilai for g in grades_map.values()]
        avg_score = round(sum(scores) / len(scores), 2)
        m1, m2, m3, m4, m5 = st.columns(5)
        m1.metric("Total LJK", len(filtered))
        m2.metric("Rata-rata Nilai", f"{avg_score}")
        m3.metric("Nilai Tertinggi", f"{max(scores)}")
        m4.metric("Nilai Terendah", f"{min(scores)}")
        m5.metric("Perlu Dicek", warn_count)
    else:
        m1, m2, m3 = st.columns(3)
        m1.metric("Total LJK", len(filtered))
        m2.metric("Terbaca Bersih", clean_count)
        m3.metric("Perlu Dicek", warn_count)

    max_q = _determine_question_count(filtered, question_mode, active_key)
    df = _build_dataframe(filtered, max_q, grades_map if has_key else None)
    st.dataframe(df, use_container_width=True, hide_index=True)

    analysis_df = build_item_analysis(filtered, active_key) if has_key else None
    if analysis_df is not None and not analysis_df.empty:
        with st.expander("Analisis Butir Soal (% Benar per Nomor)"):
            st.dataframe(analysis_df, use_container_width=True, hide_index=True)

    # Tombol ekspor
    exp1, exp2, exp3 = st.columns(3)
    export_prefix = "hasil_koreksi_ljk" if has_key else "hasil_scan_ljk"
    with exp1:
        st.download_button(
            "Download Excel (.xlsx)",
            data=_df_to_excel_bytes(df, analysis_df),
            file_name=f"{export_prefix}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
        )
    with exp2:
        st.download_button(
            "Download CSV (.csv)",
            data=df.to_csv(index=False).encode("utf-8-sig"),
            file_name=f"{export_prefix}.csv",
            mime="text/csv",
            use_container_width=True,
        )
    with exp3:
        json_items = []
        for r in filtered:
            item = r.to_dict()
            if has_key and r.filename in grades_map:
                g = grades_map[r.filename]
                item["koreksi"] = {
                    "total_soal": g.total_soal,
                    "benar": g.benar,
                    "salah": g.salah,
                    "kosong": g.kosong,
                    "ganda": g.ganda,
                    "nilai": g.nilai,
                }
            json_items.append(item)
        json_payload = json.dumps(json_items, ensure_ascii=False, indent=2).encode("utf-8")
        st.download_button(
            "Download JSON (.json)",
            data=json_payload,
            file_name=f"{export_prefix}.json",
            mime="application/json",
            use_container_width=True,
        )

    # Verifikasi Visual LJK
    if filtered:
        st.divider()
        st.subheader("Verifikasi Visual LJK")
        label_map = {
            f"{r.filename} — {r.nama or '(Tanpa Nama)'} [{r.nopes or '-'}]": r
            for r in filtered
        }
        chosen_label = st.selectbox("Pilih lembar LJK", options=list(label_map.keys()))
        chosen = label_map[chosen_label]
        chosen_grade = grades_map.get(chosen.filename) if has_key else None

        left, right = st.columns([1.0, 1.2])
        with left:
            meta_md = (
                f"**Nama:** `{chosen.nama or '-'}`  \n"
                f"**No. Peserta:** `{chosen.nopes or '-'}`  \n"
                f"**Kelas:** `{chosen.kelas or '-'}`  \n"
                f"**Mapel:** `{chosen.mapel or '-'}`  \n"
                f"**Terjawab:** `{chosen.terjawab} / {max_q}`"
            )
            if chosen_grade is not None:
                meta_md += (
                    f"  \n**Hasil Koreksi:** Benar `{chosen_grade.benar}` | "
                    f"Salah `{chosen_grade.salah}` | Kosong `{chosen_grade.kosong}` | "
                    f"**Nilai: `{chosen_grade.nilai}`**"
                )
            st.markdown(meta_md)

            if chosen.warnings:
                st.warning("\n".join(f"- {w}" for w in chosen.warnings))
            else:
                st.success("Semua bagian terbaca bersih tanpa peringatan.")

            st.markdown("**Daftar Jawaban:**")
            c1, c2, c3 = st.columns(3)
            cols = (c1, c2, c3)
            for block_idx, col in enumerate(cols):
                start = block_idx * 20
                end = start + 20
                lines = []
                for q_num in range(start + 1, end + 1):
                    ans = chosen.jawaban[q_num - 1] or "-"
                    if chosen_grade is not None and q_num in active_key:
                        st_code = chosen_grade.status_per_soal[q_num - 1]
                        exp_ans = active_key[q_num]
                        if st_code == "B":
                            lines.append(f"`{q_num:02d}.` **{ans}** ✅")
                        elif st_code == "K":
                            lines.append(f"`{q_num:02d}.` **-** ⬜ *({exp_ans})*")
                        else:
                            lines.append(f"`{q_num:02d}.` **{ans}** ❌ *({exp_ans})*")
                    else:
                        lines.append(f"`{q_num:02d}.` **{ans}**")
                col.markdown("  \n".join(lines))

        with right:
            if chosen.overlay_png:
                st.image(
                    chosen.overlay_png,
                    caption=(
                        f"Overlay deteksi OMR: {chosen.filename} "
                        "(Hijau = terbaca, Oranye = tipis, Merah = ganda)"
                    ),
                    use_container_width=True,
                )
            else:
                st.info("Gambar overlay tidak tersedia untuk file ini.")


if __name__ == "__main__":
    main()
