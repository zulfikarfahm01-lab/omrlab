"""Langkah 3: Ringkasan Hasil, Pencocokan Kunci, Analisis Butir, & Ekspor Excel 3 Sheet."""

from __future__ import annotations

import streamlit as st

from omr.crops import ReviewItem, collect_review_items, render_review_crop_png
from omr.engine import OMRResult, apply_manual_edits
from omr.template_config import ANSWER_OPTIONS, get_template
from scoring import (
    AnswerKey,
    GradeResult,
    build_excel_workbook_bytes,
    build_item_analysis,
    build_jawaban_dataframe,
    build_nilai_dataframe,
    build_results_json_bytes,
    grade_with_answer_key,
    match_answer_key,
)


def _compute_all_grades(
    items: list[tuple[str, OMRResult]],
    keys: list[AnswerKey],
    manual_key_map: dict[str, str],
) -> tuple[dict[str, GradeResult], dict[str, str], dict[str, AnswerKey]]:
    """Cocokkan dan nilai setiap lembar; jangan pernah menilai diam-diam bila tidak cocok."""
    grades_by_id: dict[str, GradeResult] = {}
    status_by_id: dict[str, str] = {}
    matched_key_by_id: dict[str, AnswerKey] = {}

    for sid, res in items:
        if res.error:
            status_by_id[sid] = "error"
            continue
        chosen_key, status = match_answer_key(res, keys, manual_key_id=manual_key_map.get(sid))
        status_by_id[sid] = status
        if chosen_key is not None:
            matched_key_by_id[sid] = chosen_key
            grades_by_id[sid] = grade_with_answer_key(res, chosen_key)

    return grades_by_id, status_by_id, matched_key_by_id


def _render_review_queue(
    all_items: list[tuple[str, OMRResult]],
    matched_key_by_id: dict[str, AnswerKey],
    effective_cal_fn,
) -> None:
    """Antrean 'Perlu dicek' dengan potongan gambar (crop) dan koreksi 1 ketuk."""
    results_store: dict[str, OMRResult] = st.session_state["results"]
    raw_cache: dict[str, bytes] = st.session_state["raw_cache"]
    skipped: set[tuple[str, str, int | None]] = st.session_state.setdefault("skipped_review_items", set())

    queue: list[ReviewItem] = []
    for sid, res in all_items:
        k = matched_key_by_id.get(sid)
        n_q = k.num_questions if k is not None else None
        for item in collect_review_items(sid, res, num_key_questions=n_q):
            token = (item.sheet_id, item.kind, item.question_num)
            if token not in skipped:
                queue.append(item)

    if not queue:
        return

    st.divider()
    with st.expander(f"⚠ Antrean Perlu Dicek ({len(queue)} temuan)", expanded=True):
        item = queue[0]
        res = results_store[item.sheet_id]
        st.markdown(
            f"**Temuan 1 dari {len(queue)}:** `{item.filename}` ({res.nama or 'Tanpa Nama'}) — "
            f"**{item.reason}** (terbaca: `{item.current_value or 'kosong'}`)"
        )

        # Tampilkan potongan gambar (crop) tepat di area bermasalah
        if item.sheet_id in raw_cache:
            crop_png = render_review_crop_png(
                raw_cache[item.sheet_id],
                item,
                calibration=effective_cal_fn(item.sheet_id),
                template_id=res.template_id,
            )
            if crop_png:
                st.image(crop_png, caption=f"Potongan gambar: {item.reason}", use_container_width=True)

        tpl = get_template(res.template_id)

        # Koreksi 1 ketuk sesuai jenis temuan
        if item.kind == "jawaban" and item.question_num is not None:
            st.caption("Ketuk jawaban yang benar sesuai gambar di atas:")
            cols = st.columns(6)
            choices = list(ANSWER_OPTIONS) + ["Kosong"]
            for col, opt in zip(cols, choices):
                with col:
                    if st.button(
                        opt,
                        key=f"qfix_{item.sheet_id}_{item.question_num}_{opt}",
                        use_container_width=True,
                    ):
                        new_val = "" if opt == "Kosong" else opt
                        results_store[item.sheet_id] = apply_manual_edits(
                            res, jawaban_updates={item.question_num: new_val}
                        )
                        if opt == "Kosong":
                            skipped.add((item.sheet_id, item.kind, item.question_num))
                        st.rerun()

        elif item.kind == "kelas":
            st.caption("Ketuk Kelas yang benar:")
            k_cols = st.columns(3)
            for idx, kl in enumerate(tpl.kelas_labels):
                with k_cols[idx % 3]:
                    if st.button(kl, key=f"kfix_{item.sheet_id}_{kl}", use_container_width=True):
                        results_store[item.sheet_id] = apply_manual_edits(res, kelas=kl)
                        st.rerun()

        elif item.kind == "mapel":
            chosen_m = st.selectbox(
                "Pilih Mapel yang benar",
                options=list(tpl.all_mapel_labels),
                key=f"mfix_sel_{item.sheet_id}",
            )
            if st.button("Simpan Mapel", key=f"mfix_btn_{item.sheet_id}", type="primary", use_container_width=True):
                results_store[item.sheet_id] = apply_manual_edits(res, mapel=chosen_m)
                st.rerun()

        else:  # nama atau nopes
            new_txt = st.text_input(
                "Perbaiki " + ("Nama Peserta" if item.kind == "nama" else "Nomor Peserta"),
                value=item.current_value,
                key=f"tfix_in_{item.sheet_id}_{item.kind}",
            )
            if st.button("Simpan Perbaikan", key=f"tfix_btn_{item.sheet_id}_{item.kind}", type="primary", use_container_width=True):
                if item.kind == "nama":
                    results_store[item.sheet_id] = apply_manual_edits(res, nama=new_txt)
                else:
                    results_store[item.sheet_id] = apply_manual_edits(res, nopes=new_txt)
                st.rerun()

        if st.button("Lewati temuan ini (biarkan apa adanya)", key=f"skip_rev_{item.sheet_id}_{item.kind}_{item.question_num}", use_container_width=True):
            skipped.add((item.sheet_id, item.kind, item.question_num))
            st.rerun()


def render_results_step(sensitivity: float, rescan_fn, effective_cal_fn=None) -> None:
    """Tampilkan halaman Langkah 3: Ringkasan, Verifikasi, Tabel, Analisis Butir, & Unduh."""
    st.subheader("Langkah 3 · Hasil & Verifikasi")

    results_store: dict[str, OMRResult] = st.session_state["results"]
    all_items = list(results_store.items())
    if not all_items:
        st.info("Belum ada lembar LJK yang di-scan.")
        if st.button("Ke Langkah 2 · Scan LJK", type="primary", use_container_width=True):
            st.session_state["current_step"] = "scan"
            st.rerun()
        return

    keys_list: list[AnswerKey] = st.session_state["answer_keys"]
    manual_key_map: dict[str, str] = st.session_state["manual_key_map"]

    grades_by_id, status_by_id, matched_key_by_id = _compute_all_grades(
        all_items, keys_list, manual_key_map
    )

    # Ringkasan KPI (mobile-friendly: 2 kolom per baris agar tidak sempit di HP)
    graded_vals = [g.nilai for g in grades_by_id.values()]
    tuntas_cnt = sum(1 for g in grades_by_id.values() if g.tuntas)
    needs_check_ids = [
        sid
        for sid, r in all_items
        if r.error
        or r.warnings
        or status_by_id.get(sid) in {"unmatched", "ambiguous"}
    ]

    r1_c1, r1_c2 = st.columns(2)
    r1_c1.metric("Jumlah Lembar", len(all_items))
    r1_c2.metric("Perlu Dicek", len(needs_check_ids))

    if graded_vals:
        pct_tuntas = round((tuntas_cnt / len(graded_vals)) * 100.0, 1)
        r2_c1, r2_c2 = st.columns(2)
        r2_c1.metric("Rata-rata Nilai", f"{round(sum(graded_vals) / len(graded_vals), 2)}")
        r2_c2.metric("Tuntas (≥ KKM)", f"{pct_tuntas}% ({tuntas_cnt}/{len(graded_vals)})")
        r3_c1, r3_c2 = st.columns(2)
        r3_c1.metric("Nilai Tertinggi", f"{max(graded_vals)}")
        r3_c2.metric("Nilai Terendah", f"{min(graded_vals)}")

    # Peringatan bila ada lembar yang belum cocok kunci
    unmatched_ids = [
        sid for sid, st_val in status_by_id.items() if st_val in {"unmatched", "ambiguous"}
    ]
    if unmatched_ids and keys_list:
        st.warning(
            f"⚠ {len(unmatched_ids)} lembar belum dinilai karena Mapel/Kelas tidak cocok atau "
            "ada lebih dari satu paket kunci. Pilih kuncinya di bagian **Pilih Kunci Manual** di bawah."
        )
        with st.expander(f"Pilih Kunci Manual ({len(unmatched_ids)} lembar)"):
            key_opts = {"-- Pilih kunci --": ""} | {k.label: k.key_id for k in keys_list}
            for sid in unmatched_ids:
                r = results_store[sid]
                chosen_lbl = st.selectbox(
                    f"{r.filename} ({r.nama or 'Tanpa Nama'} · {r.mapel or 'Tanpa Mapel'} · {r.kelas or '-'})",
                    options=list(key_opts.keys()),
                    key=f"pick_key_{sid}",
                )
                if key_opts[chosen_lbl]:
                    manual_key_map[sid] = key_opts[chosen_lbl]
                    st.rerun()

    # Antrean Perlu Dicek dengan potongan gambar & koreksi 1 ketuk
    if effective_cal_fn is not None:
        _render_review_queue(all_items, matched_key_by_id, effective_cal_fn)

    # Pencarian & Filter (ramah HP)
    st.divider()
    search_q = st.text_input(
        "Cari Nama atau No. Peserta",
        placeholder="Ketik nama atau nomor peserta...",
        key="results_search_q",
    ).strip().lower()

    fc1, fc2, fc3 = st.columns(3)
    kelas_opts = ["Semua"] + sorted({r.kelas for _, r in all_items if r.kelas})
    mapel_opts = ["Semua"] + sorted({r.mapel for _, r in all_items if r.mapel})
    with fc1:
        f_kelas = st.selectbox("Kelas", options=kelas_opts, key="res_filter_kelas")
    with fc2:
        f_mapel = st.selectbox("Mapel", options=mapel_opts, key="res_filter_mapel")
    with fc3:
        f_status = st.selectbox(
            "Status",
            options=["Semua", "Perlu dicek", "Sudah bersih"],
            key="res_filter_status",
        )

    filtered_items = []
    for sid, r in all_items:
        if search_q and search_q not in r.nama.lower() and search_q not in r.nopes.lower():
            continue
        if f_kelas != "Semua" and r.kelas != f_kelas:
            continue
        if f_mapel != "Semua" and r.mapel != f_mapel:
            continue
        is_flagged = sid in needs_check_ids
        if f_status == "Perlu dicek" and not is_flagged:
            continue
        if f_status == "Sudah bersih" and is_flagged:
            continue
        filtered_items.append((sid, r))

    # Tabel ringkas Nilai (tanpa 60 kolom agar nyaman di HP)
    nilai_df = build_nilai_dataframe(
        filtered_items,
        grades_by_id if keys_list else None,
        status_by_id,
    )
    st.dataframe(nilai_df, use_container_width=True, hide_index=True)

    # Tentukan jumlah soal untuk ekspor Jawaban (mendukung 60 maupun 120 soal)
    max_q = 40
    for sid, r in filtered_items:
        if sid in matched_key_by_id:
            max_q = max(max_q, matched_key_by_id[sid].num_questions)
        for idx_q in range(len(r.jawaban) - 1, -1, -1):
            if r.jawaban[idx_q] != "":
                max_q = max(max_q, idx_q + 1)
                break
    jawaban_df = build_jawaban_dataframe(filtered_items, max_questions=max_q)

    # Analisis Butir Soal (dikelompokkan per kunci yang dipakai)
    analysis_df = None
    used_keys: dict[str, AnswerKey] = {}
    for sid, _ in filtered_items:
        if sid in matched_key_by_id:
            k = matched_key_by_id[sid]
            used_keys[k.key_id] = k

    if used_keys:
        with st.expander("Analisis Butir Soal (% Benar & Sebaran Pilihan A–E)"):
            sel_k_label = st.selectbox(
                "Pilih kunci untuk analisis butir",
                options=[k.label for k in used_keys.values()],
                key="analysis_key_select",
            )
            sel_key = next(k for k in used_keys.values() if k.label == sel_k_label)
            key_sheets = [
                r for sid, r in filtered_items if matched_key_by_id.get(sid) is sel_key
            ]
            analysis_df = build_item_analysis(key_sheets, sel_key)
            st.dataframe(analysis_df, use_container_width=True, hide_index=True)
    else:
        analysis_df = None

    # Tombol Unduh (Satu tombol utama: Unduh Excel 3 sheet)
    st.divider()
    xlsx_bytes = build_excel_workbook_bytes(nilai_df, jawaban_df, analysis_df)
    st.download_button(
        "Unduh Laporan Excel (.xlsx — Nilai, Jawaban, Analisis Butir)",
        data=xlsx_bytes,
        file_name="laporan_ljk_omr.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        type="primary",
        use_container_width=True,
    )
    with st.expander("Format unduhan lainnya (CSV / JSON)"):
        e1, e2 = st.columns(2)
        with e1:
            st.download_button(
                "Unduh CSV Nilai (.csv)",
                data=nilai_df.to_csv(index=False).encode("utf-8-sig"),
                file_name="nilai_ljk_omr.csv",
                mime="text/csv",
                use_container_width=True,
            )
        with e2:
            st.download_button(
                "Unduh JSON Lengkap (.json)",
                data=build_results_json_bytes(filtered_items, grades_by_id if keys_list else None),
                file_name="hasil_ljk_omr.json",
                mime="application/json",
                use_container_width=True,
            )

    # Panel Edit & Verifikasi cepat per lembar
    if filtered_items:
        st.divider()
        with st.expander("Periksa & Edit Detail per Lembar", expanded=bool(needs_check_ids)):
            lbl_map = {
                f"{'⚠ ' if sid in needs_check_ids else '✓ '}{r.filename} — {r.nama or 'Tanpa Nama'} [{r.nopes or '-'}]": (
                    sid,
                    r,
                )
                for sid, r in filtered_items
            }
            chosen_lbl = st.selectbox("Pilih lembar", options=list(lbl_map.keys()), key="detail_sheet_sel")
            chosen_sid, chosen_res = lbl_map[chosen_lbl]
            sheet_tpl = get_template(chosen_res.template_id)

            kelas_choices = [""] + list(sheet_tpl.kelas_labels)
            if chosen_res.kelas and chosen_res.kelas not in kelas_choices:
                kelas_choices.append(chosen_res.kelas)
            mapel_choices = [""] + list(sheet_tpl.all_mapel_labels)
            if chosen_res.mapel and chosen_res.mapel not in mapel_choices:
                mapel_choices.append(chosen_res.mapel)

            with st.form(key=f"quick_edit_form_{chosen_sid}"):
                ed_nama = st.text_input("Nama Peserta", value=chosen_res.nama)
                ed_nopes = st.text_input("Nomor Peserta", value=chosen_res.nopes)
                ec1, ec2 = st.columns(2)
                with ec1:
                    ed_kelas = st.selectbox(
                        "Kelas",
                        options=kelas_choices,
                        index=kelas_choices.index(chosen_res.kelas)
                        if chosen_res.kelas in kelas_choices
                        else 0,
                    )
                with ec2:
                    ed_mapel = st.selectbox(
                        "Mapel",
                        options=mapel_choices,
                        index=mapel_choices.index(chosen_res.mapel)
                        if chosen_res.mapel in mapel_choices
                        else 0,
                    )
                if st.form_submit_button("Simpan Perubahan Identitas", type="primary", use_container_width=True):
                    results_store[chosen_sid] = apply_manual_edits(
                        chosen_res,
                        nama=ed_nama,
                        nopes=ed_nopes,
                        kelas=ed_kelas,
                        mapel=ed_mapel,
                    )
                    st.success("Perubahan disimpan.")
                    st.rerun()

            if chosen_res.overlay_png:
                st.image(chosen_res.overlay_png, caption=chosen_res.filename, use_container_width=True)
