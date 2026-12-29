"""Langkah 1: Pengelolaan Multi-Kunci Jawaban (ketuk grid, teks, Excel, foto HP kunci)."""

from __future__ import annotations

import streamlit as st

from omr.engine import scan_ljk
from omr.template_config import DEFAULT_TEMPLATE_ID, get_template
from scoring import (
    AnswerKey,
    ScoringConfig,
    VALID_OPTION_SET,
    build_key_template_excel,
    export_keys_json,
    import_keys_json,
    parse_answer_key_file_extended,
    parse_text_key_extended,
)


def _init_draft() -> None:
    if "key_draft_answers" not in st.session_state:
        st.session_state["key_draft_answers"] = {}
    if "key_draft_bonus" not in st.session_state:
        st.session_state["key_draft_bonus"] = set()
    if "key_draft_source" not in st.session_state:
        st.session_state["key_draft_source"] = "Input Manual"
    if "key_draft_edit_id" not in st.session_state:
        st.session_state["key_draft_edit_id"] = None
    if "key_draft_overlay" not in st.session_state:
        st.session_state["key_draft_overlay"] = None


def _load_key_into_draft(key: AnswerKey) -> None:
    st.session_state["key_draft_edit_id"] = key.key_id
    st.session_state["key_draft_mapel"] = key.mapel
    st.session_state["key_draft_kelas"] = key.kelas or "Semua Kelas"
    st.session_state["key_draft_paket"] = key.paket
    st.session_state["key_draft_num_q"] = key.num_questions
    st.session_state["key_draft_kkm"] = float(key.kkm)
    st.session_state["key_draft_score_mode"] = (
        "Skala 0–100" if key.scoring.mode == "scale_100" else "Skor Custom"
    )
    st.session_state["key_draft_p_benar"] = float(key.scoring.correct_points)
    st.session_state["key_draft_p_salah"] = float(key.scoring.wrong_points)
    st.session_state["key_draft_p_kosong"] = float(key.scoring.blank_points)
    st.session_state["key_draft_answers"] = {k: set(v) for k, v in key.answers.items()}
    st.session_state["key_draft_bonus"] = set(key.bonus_questions)
    st.session_state["key_draft_source"] = key.source or "Diedit"
    st.session_state["key_draft_overlay"] = None
    # Hapus widget state pills agar sinkron ulang
    for q in range(1, 121):
        st.session_state.pop(f"pill_q_{q}", None)


def _reset_draft() -> None:
    st.session_state["key_draft_edit_id"] = None
    st.session_state["key_draft_answers"] = {}
    st.session_state["key_draft_bonus"] = set()
    st.session_state["key_draft_source"] = "Input Manual"
    st.session_state["key_draft_overlay"] = None
    for q in range(1, 121):
        st.session_state.pop(f"pill_q_{q}", None)


def render_keys_step(sensitivity: float, template_id: str = DEFAULT_TEMPLATE_ID) -> None:
    """Tampilkan halaman Langkah 1: Kelola Multi-Kunci Jawaban."""
    _init_draft()
    tpl = get_template(template_id)
    keys_list: list[AnswerKey] = st.session_state["answer_keys"]

    st.subheader("Langkah 1 · Siapkan Kunci Jawaban")

    # 1. Daftar kunci yang sudah tersimpan + Ekspor/Impor JSON
    if keys_list:
        st.markdown(f"**Kunci tersimpan ({len(keys_list)}):**")
        for idx, k in enumerate(keys_list):
            bonus_txt = f" · {len(k.bonus_questions)} bonus" if k.bonus_questions else ""
            c_info, c_edit, c_del = st.columns([3.0, 1.0, 1.0])
            with c_info:
                st.markdown(
                    f"**{k.label}**  \n"
                    f"<span style='color:#374151;font-size:0.86rem'>"
                    f"{len(k.active_question_numbers())} soal · KKM {k.kkm:g}{bonus_txt}"
                    f"</span>",
                    unsafe_allow_html=True,
                )
            with c_edit:
                if st.button("Ubah", key=f"edit_key_{k.key_id}", use_container_width=True):
                    _load_key_into_draft(k)
                    st.rerun()
            with c_del:
                if st.button("Hapus", key=f"ask_del_key_{k.key_id}", use_container_width=True):
                    st.session_state["confirm_delete_key_id"] = k.key_id

            if st.session_state.get("confirm_delete_key_id") == k.key_id:
                st.warning(f"Hapus kunci **{k.label}**?")
                d1, d2 = st.columns(2)
                with d1:
                    if st.button("Ya, Hapus", key=f"yes_del_{k.key_id}", type="primary", use_container_width=True):
                        keys_list.pop(idx)
                        st.session_state["confirm_delete_key_id"] = None
                        st.rerun()
                with d2:
                    if st.button("Batal", key=f"no_del_{k.key_id}", use_container_width=True):
                        st.session_state["confirm_delete_key_id"] = None
                        st.rerun()

        # Ekspor / Impor JSON agar kunci aman lintas sesi Streamlit Cloud
        with st.expander("Simpan / Muat Ulang Kunci (JSON)"):
            st.caption(
                "Simpan daftar kunci ke file JSON agar tidak perlu mengetik ulang saat membuka aplikasi lagi."
            )
            st.download_button(
                "Ekspor Semua Kunci (.json)",
                data=export_keys_json(keys_list),
                file_name="paket_kunci_ljk.json",
                mime="application/json",
                use_container_width=True,
            )
            imp_file = st.file_uploader(
                "Impor file paket kunci (.json)",
                type=["json"],
                key="import_keys_json_uploader",
            )
            if imp_file is not None and st.button("Impor Kunci JSON", use_container_width=True):
                try:
                    imported = import_keys_json(imp_file.getvalue())
                    existing_ids = {k.key_id for k in keys_list}
                    added = 0
                    for item in imported:
                        if item.key_id in existing_ids:
                            keys_list[:] = [item if x.key_id == item.key_id else x for x in keys_list]
                        else:
                            keys_list.append(item)
                        added += 1
                    st.success(f"Berhasil mengimpor {added} kunci jawaban.")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Gagal mengimpor JSON: {exc}")

        st.divider()
    else:
        with st.expander("Sudah punya file cadangan kunci (.json)? Impor di sini"):
            imp_empty = st.file_uploader(
                "Pilih file paket kunci (.json)",
                type=["json"],
                key="import_keys_json_empty",
            )
            if imp_empty is not None and st.button("Impor Kunci JSON", key="btn_imp_empty", use_container_width=True):
                try:
                    imported = import_keys_json(imp_empty.getvalue())
                    keys_list.extend(imported)
                    st.success(f"Berhasil mengimpor {len(imported)} kunci jawaban.")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Gagal mengimpor JSON: {exc}")

    # 2. Form Identitas Kunci (Mapel, Kelas, Paket, Jumlah Soal, KKM)
    editing_id = st.session_state.get("key_draft_edit_id")
    st.markdown("### " + ("Ubah Kunci Jawaban" if editing_id else "Buat Kunci Jawaban Baru"))

    mapel_opts = list(tpl.all_mapel_labels)
    if st.session_state.get("key_draft_mapel") not in mapel_opts:
        st.session_state["key_draft_mapel"] = mapel_opts[0]
    kelas_opts = ["Semua Kelas"] + list(tpl.kelas_labels)
    if st.session_state.get("key_draft_kelas") not in kelas_opts:
        st.session_state["key_draft_kelas"] = "Semua Kelas"
    default_q = min(tpl.total_questions, int(st.session_state.get("key_draft_num_q", 40 if tpl.total_questions == 60 else 120)))

    c_id1, c_id2 = st.columns(2)
    with c_id1:
        mapel = st.selectbox(
            "Mata Pelajaran",
            options=mapel_opts,
            key="key_draft_mapel",
        )
        paket = st.text_input(
            "Paket Soal (opsional)",
            placeholder="Contoh: A, B, atau kosongkan",
            key="key_draft_paket",
        ).strip().upper()
    with c_id2:
        kelas_choice = st.selectbox(
            "Kelas",
            options=kelas_opts,
            key="key_draft_kelas",
        )
        num_q = st.number_input(
            f"Jumlah Soal (1–{tpl.total_questions})",
            min_value=1,
            max_value=tpl.total_questions,
            value=default_q,
            step=1,
            key="key_draft_num_q",
        )
    kelas = "" if kelas_choice == "Semua Kelas" else kelas_choice

    # 3. Empat Cara Input Kunci
    input_method = st.radio(
        "Cara mengisi kunci jawaban",
        options=["Ketuk A–E", "Tempel Teks", "Upload Excel/CSV", "Foto LJK Kunci"],
        horizontal=True,
        key="key_input_method",
    )

    draft_ans: dict[int, set[str]] = st.session_state["key_draft_answers"]
    draft_bonus: set[int] = st.session_state["key_draft_bonus"]

    if input_method == "Tempel Teks":
        raw_txt = st.text_area(
            "Tempel daftar kunci",
            height=120,
            placeholder="Contoh: ABCDE ACBDA  atau  1.A 2.C 3.B/D 4.BONUS",
            key="key_paste_text_input",
        )
        if st.button("Isi ke Grid Kunci", use_container_width=True):
            try:
                parsed_a, parsed_b = parse_text_key_extended(raw_txt)
                st.session_state["key_draft_answers"] = parsed_a
                st.session_state["key_draft_bonus"] = parsed_b
                st.session_state["key_draft_source"] = "Tempel Teks"
                for q in range(1, 121):
                    st.session_state.pop(f"pill_q_{q}", None)
                st.success(f"Terbaca {len(parsed_a) + len(parsed_b)} nomor. Periksa di bawah lalu simpan.")
                st.rerun()
            except Exception as exc:
                st.error(str(exc))

    elif input_method == "Upload Excel/CSV":
        st.download_button(
            f"Unduh Template Excel ({int(num_q)} Soal)",
            data=build_key_template_excel(int(num_q)),
            file_name=f"template_kunci_{int(num_q)}_soal.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
        )
        up_key = st.file_uploader(
            "Pilih file kunci (.xlsx, .csv, .txt, .json)",
            type=["xlsx", "xls", "csv", "txt", "json"],
            key="key_file_upload_v2",
        )
        if up_key is not None and st.button("Baca File Kunci", use_container_width=True):
            try:
                parsed_a, parsed_b = parse_answer_key_file_extended(up_key.getvalue(), up_key.name)
                st.session_state["key_draft_answers"] = parsed_a
                st.session_state["key_draft_bonus"] = parsed_b
                st.session_state["key_draft_source"] = f"File: {up_key.name}"
                for q in range(1, 121):
                    st.session_state.pop(f"pill_q_{q}", None)
                st.success(f"Terbaca {len(parsed_a) + len(parsed_b)} nomor dari {up_key.name}.")
                st.rerun()
            except Exception as exc:
                st.error(f"Gagal membaca file kunci: {exc}")

    elif input_method == "Foto LJK Kunci":
        st.caption(
            "Foto atau pilih gambar lembar LJK yang sudah diisi kunci jawabannya. "
            "Hasil baca ditampilkan dulu agar bisa Anda periksa sebelum disimpan."
        )
        master_photo = st.file_uploader(
            "Foto / Pilih Gambar LJK Kunci (JPG, PNG, TIF)",
            type=["jpg", "jpeg", "png", "tif", "tiff"],
            key="key_master_photo_v2",
        )
        if master_photo is not None and st.button("Baca Foto LJK Kunci", use_container_width=True):
            res = scan_ljk(
                master_photo.getvalue(),
                filename=master_photo.name,
                sensitivity=sensitivity,
                render_overlay=True,
                template_id=tpl.template_id,
            )
            if res.error:
                st.error(f"Foto belum bisa dibaca: {res.error}")
            else:
                extracted: dict[int, set[str]] = {}
                for idx_q in range(min(int(num_q), len(res.jawaban))):
                    ans_val = res.jawaban[idx_q]
                    if ans_val in VALID_OPTION_SET:
                        extracted[idx_q + 1] = {ans_val}
                st.session_state["key_draft_answers"] = extracted
                st.session_state["key_draft_bonus"] = set()
                st.session_state["key_draft_source"] = f"Foto LJK: {master_photo.name}"
                st.session_state["key_draft_overlay"] = res.overlay_png
                for q in range(1, 121):
                    st.session_state.pop(f"pill_q_{q}", None)
                st.success(
                    f"Terbaca {len(extracted)} dari {int(num_q)} soal. "
                    "Periksa gambar overlay dan grid di bawah sebelum menyimpan."
                )
                st.rerun()

        if st.session_state.get("key_draft_overlay"):
            st.image(
                st.session_state["key_draft_overlay"],
                caption="Pratinjau hasil baca LJK kunci — pastikan lingkaran hijau tepat.",
                use_container_width=True,
            )

    # 4. Grid Ketuk A-E ramah jari (selalu tampil agar hasil dari 4 cara input bisa diperiksa/edit)
    st.markdown("**Periksa atau ketuk jawaban tiap nomor:**")
    st.caption("Ketuk 1 huruf (A–E), ketuk >1 huruf jika ada lebih dari satu jawaban benar, atau ketuk **BONUS** jika soal dianulir.")

    updated_answers: dict[int, set[str]] = {}
    updated_bonus: set[int] = set()
    page_size = 20
    total_q = int(num_q)
    num_pages = (total_q + page_size - 1) // page_size
    page_idx = 0
    if num_pages > 1:
        page_labels = [
            f"No. {p * page_size + 1}–{min((p + 1) * page_size, total_q)}"
            for p in range(num_pages)
        ]
        chosen_page = st.segmented_control(
            "Rentang nomor",
            options=page_labels,
            default=page_labels[0],
            label_visibility="collapsed",
            key="key_grid_page",
        )
        page_idx = page_labels.index(chosen_page) if chosen_page in page_labels else 0

    start_q = page_idx * page_size + 1
    end_q = min((page_idx + 1) * page_size, total_q)

    # Salin nomor di luar halaman aktif agar tidak hilang
    for q_num in range(1, total_q + 1):
        if not (start_q <= q_num <= end_q):
            if q_num in draft_bonus:
                updated_bonus.add(q_num)
            elif q_num in draft_ans:
                updated_answers[q_num] = set(draft_ans[q_num])

    for q_num in range(start_q, end_q + 1):
        default_sel = ["BONUS"] if q_num in draft_bonus else sorted(draft_ans.get(q_num, set()))
        sel = st.pills(
            f"No. {q_num}",
            options=["A", "B", "C", "D", "E", "BONUS"],
            default=default_sel,
            selection_mode="multi",
            key=f"pill_q_{q_num}",
        )
        if "BONUS" in sel:
            updated_bonus.add(q_num)
        else:
            opts = {s for s in sel if s in VALID_OPTION_SET}
            if opts:
                updated_answers[q_num] = opts

    st.session_state["key_draft_answers"] = updated_answers
    st.session_state["key_draft_bonus"] = updated_bonus

    filled_count = len(set(updated_answers.keys()) | updated_bonus)
    st.caption(f"Terisi: **{filled_count} / {total_q} soal**")

    # 5. Pengaturan Skor & KKM (di expander agar ringkas di HP)
    with st.expander("Pengaturan Skor & KKM"):
        kkm = st.number_input(
            "KKM (batas tuntas)",
            min_value=0.0,
            max_value=100.0,
            value=float(st.session_state.get("key_draft_kkm", 75.0)),
            step=1.0,
            key="key_draft_kkm",
        )
        score_mode_label = st.radio(
            "Skema penilaian",
            options=["Skala 0–100", "Skor Custom"],
            horizontal=True,
            key="key_draft_score_mode",
        )
        if score_mode_label == "Skala 0–100":
            scoring_cfg = ScoringConfig(mode="scale_100")
            st.caption("Nilai = (Benar ÷ Jumlah Soal Kunci) × 100. Soal bonus otomatis dihitung benar.")
        else:
            s1, s2, s3 = st.columns(3)
            with s1:
                p_b = st.number_input(
                    "Bobot Benar",
                    value=float(st.session_state.get("key_draft_p_benar", 1.0)),
                    step=0.5,
                    key="key_draft_p_benar",
                )
            with s2:
                p_s = st.number_input(
                    "Pengurang Salah",
                    value=float(st.session_state.get("key_draft_p_salah", 0.0)),
                    step=0.5,
                    key="key_draft_p_salah",
                    help="Default 0 (tidak mengurangi nilai). Isi angka negatif mis. -1 jika ada penalti.",
                )
            with s3:
                p_k = st.number_input(
                    "Poin Kosong",
                    value=float(st.session_state.get("key_draft_p_kosong", 0.0)),
                    step=0.5,
                    key="key_draft_p_kosong",
                )
            scoring_cfg = ScoringConfig(
                mode="custom",
                correct_points=p_b,
                wrong_points=p_s,
                blank_points=p_k,
            )

    # 6. Satu Tombol Utama: Simpan Kunci
    if st.button(
        "Simpan Perubahan Kunci" if editing_id else "Simpan Kunci Jawaban",
        type="primary",
        use_container_width=True,
    ):
        if filled_count == 0:
            st.error("Isi minimal 1 nomor kunci jawaban terlebih dahulu.")
        else:
            new_key = AnswerKey(
                key_id=editing_id or AnswerKey(mapel=mapel).key_id,
                mapel=mapel,
                kelas=kelas,
                paket=paket,
                num_questions=total_q,
                answers=updated_answers,
                bonus_questions=updated_bonus,
                kkm=float(kkm),
                scoring=scoring_cfg,
                source=st.session_state.get("key_draft_source", "Input Manual"),
            )
            if editing_id:
                keys_list[:] = [new_key if x.key_id == editing_id else x for x in keys_list]
                st.success(f"Kunci **{new_key.label}** diperbarui — nilai otomatis dihitung ulang.")
            else:
                keys_list.append(new_key)
                st.success(f"Kunci **{new_key.label}** tersimpan ({filled_count} soal).")
            _reset_draft()
            st.rerun()

    if editing_id:
        if st.button("Batal Ubah", use_container_width=True):
            _reset_draft()
            st.rerun()

    # Tombol lanjut ke Langkah 2
    st.divider()
    if st.button("Lanjut ke Langkah 2 · Scan LJK →", use_container_width=True):
        st.session_state["current_step"] = "scan"
        st.rerun()
