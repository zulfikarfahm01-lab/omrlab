"""Langkah 2: Scan LJK (Foto HP, Upload File, Google Drive) + deteksi duplikat & mode beruntun."""

from __future__ import annotations

import hashlib
from concurrent.futures import ThreadPoolExecutor, as_completed

import streamlit as st

from integrations.gdrive import (
    DriveFile,
    download_drive_file,
    get_secret_drive_folder_id,
    get_service_account_info,
    list_folder_files,
)
from omr.engine import OMRResult, scan_ljk
from omr.template_config import DEFAULT_TEMPLATE_ID
from ui.stepper import render_empty_state_guide


def _find_duplicate_sheet_id(new_res: OMRResult, exclude_id: str = "") -> str | None:
    """Cari apakah sudah ada lembar dengan No. Peserta + Mapel yang sama."""
    nopes = (new_res.nopes or "").strip()
    mapel = (new_res.mapel or "").strip().upper()
    if not nopes or not mapel or "_" in nopes:
        return None
    for sid, existing in st.session_state["results"].items():
        if sid == exclude_id or existing.error:
            continue
        if existing.nopes.strip() == nopes and existing.mapel.strip().upper() == mapel:
            return sid
    return None


def _store_or_queue_duplicate(
    sheet_id: str,
    raw_bytes: bytes,
    res: OMRResult,
) -> str:
    """Simpan hasil ke session_state atau antrekan konfirmasi jika duplikat (No. Peserta + Mapel)."""
    dup_id = _find_duplicate_sheet_id(res, exclude_id=sheet_id)
    if dup_id is not None:
        st.session_state["pending_duplicates"].append(
            {
                "new_id": sheet_id,
                "existing_id": dup_id,
                "raw_bytes": raw_bytes,
                "result": res,
            }
        )
        return "duplicate"
    st.session_state["raw_cache"][sheet_id] = raw_bytes
    st.session_state["results"][sheet_id] = res
    st.session_state["last_scanned_id"] = sheet_id
    return "saved"


def _render_duplicate_prompts() -> None:
    pending: list[dict] = st.session_state.get("pending_duplicates", [])
    if not pending:
        return

    st.warning(f"Ditemukan {len(pending)} lembar duplikat (No. Peserta & Mapel sama):")
    item = pending[0]
    res: OMRResult = item["result"]
    existing: OMRResult | None = st.session_state["results"].get(item["existing_id"])
    old_name = existing.filename if existing else item["existing_id"]
    st.markdown(
        f"**{res.filename}** memiliki No. Peserta `{res.nopes}` dan Mapel `{res.mapel}` "
        f"yang sama dengan **{old_name}** ({existing.nama if existing else '-'})."
    )
    d1, d2 = st.columns(2)
    with d1:
        if st.button("Ganti Data Lama", key="dup_replace_btn", type="primary", use_container_width=True):
            old_id = item["existing_id"]
            st.session_state["raw_cache"].pop(old_id, None)
            st.session_state["results"].pop(old_id, None)
            st.session_state["raw_cache"][item["new_id"]] = item["raw_bytes"]
            st.session_state["results"][item["new_id"]] = res
            st.session_state["last_scanned_id"] = item["new_id"]
            pending.pop(0)
            st.rerun()
    with d2:
        if st.button("Lewati Lembar Ini", key="dup_skip_btn", use_container_width=True):
            pending.pop(0)
            st.rerun()


def _sync_drive_batch(
    files: list[DriveFile],
    sensitivity: float,
    effective_cal_fn,
    force_rescan: bool = False,
    template_id: str = DEFAULT_TEMPLATE_ID,
) -> tuple[int, int, int]:
    results = st.session_state["results"]
    raw_cache = st.session_state["raw_cache"]
    targets = [f for f in files if force_rescan or f"gdrive:{f.file_id}" not in results]
    if not targets:
        return 0, 0, 0

    sa_info = get_service_account_info(st.secrets)
    progress = st.progress(0.0, text=f"Menyiapkan {len(targets)} lembar...")
    to_download = [f for f in targets if f"gdrive:{f.file_id}" not in raw_cache]

    if to_download:
        done_dl = 0
        with ThreadPoolExecutor(max_workers=3) as pool:
            future_map = {
                pool.submit(download_drive_file, f.file_id, sa_info): f for f in to_download
            }
            for fut in as_completed(future_map):
                df = future_map[fut]
                sid = f"gdrive:{df.file_id}"
                try:
                    raw_cache[sid] = fut.result()
                except Exception as exc:
                    results[sid] = OMRResult(
                        filename=df.name,
                        nama="",
                        nopes="",
                        kelas="",
                        mapel="",
                        jawaban=[""] * 60,
                        terjawab=0,
                        warnings=[f"Gagal mengunduh dari Drive: {exc}"],
                        error=str(exc),
                    )
                done_dl += 1
                progress.progress(
                    min(0.55, 0.55 * done_dl / len(to_download)),
                    text=f"Mengunduh dari Google Drive ({done_dl}/{len(to_download)})...",
                )

    ok_cnt, err_cnt, dup_cnt = 0, 0, 0
    for idx, df in enumerate(targets, start=1):
        sid = f"gdrive:{df.file_id}"
        if sid in raw_cache:
            res = scan_ljk(
                raw_cache[sid],
                filename=df.name,
                sensitivity=sensitivity,
                calibration=effective_cal_fn(sid),
                template_id=template_id,
            )
            if res.error:
                results[sid] = res
                err_cnt += 1
            else:
                outcome = _store_or_queue_duplicate(sid, raw_cache[sid], res)
                if outcome == "duplicate":
                    dup_cnt += 1
                else:
                    ok_cnt += 1
        else:
            err_cnt += 1
        progress.progress(
            0.55 + 0.45 * idx / len(targets),
            text=f"Membaca ({idx}/{len(targets)}): {df.name}",
        )

    progress.empty()
    return ok_cnt, err_cnt, dup_cnt


def render_scan_step(
    sensitivity: float,
    effective_cal_fn,
    rescan_fn,
    template_id: str = DEFAULT_TEMPLATE_ID,
) -> None:
    """Tampilkan halaman Langkah 2: Scan LJK (Foto HP, Upload File, Google Drive)."""
    st.subheader("Langkah 2 · Scan Lembar Jawaban")

    if not st.session_state["answer_keys"] and not st.session_state["results"]:
        render_empty_state_guide()
        st.write("")

    _render_duplicate_prompts()

    mode = st.segmented_control(
        "Pilih sumber gambar",
        options=["Foto HP", "Upload File", "Google Drive"],
        default=st.session_state.get("scan_mode", "Foto HP"),
        label_visibility="collapsed",
        key="scan_mode",
    )
    if not mode:
        mode = "Foto HP"

    if mode == "Foto HP":
        st.caption(
            "Gunakan kamera bawaan HP (resolusi penuh) atau pilih beberapa foto LJK dari galeri sekaligus. "
            "Kualitas foto dicek otomatis sebelum dibaca."
        )
        batch_counter = st.session_state.get("phone_batch_counter", 0)
        photos = st.file_uploader(
            "Ambil Foto atau Pilih dari Galeri (JPG, PNG)",
            type=["jpg", "jpeg", "png"],
            accept_multiple_files=True,
            key=f"phone_uploader_{batch_counter}",
        )
        if photos:
            if st.button(f"Baca {len(photos)} Foto LJK", type="primary", use_container_width=True):
                prog = st.progress(0.0, text="Memeriksa kualitas & membaca foto LJK...")
                ok_c, err_c, dup_c = 0, 0, 0
                failed_notes: list[str] = []
                for idx, pf in enumerate(photos, start=1):
                    raw_bytes = pf.getvalue()
                    digest = hashlib.sha1(raw_bytes).hexdigest()[:10]
                    sid = f"hp:{digest}:{pf.name}"
                    res = scan_ljk(
                        raw_bytes,
                        filename=pf.name,
                        sensitivity=sensitivity,
                        calibration=effective_cal_fn(sid),
                        check_quality=True,
                        template_id=template_id,
                    )
                    if res.error:
                        st.session_state["raw_cache"][sid] = raw_bytes
                        st.session_state["results"][sid] = res
                        st.session_state["last_scanned_id"] = sid
                        failed_notes.append(f"**{pf.name}:** {res.error}")
                        err_c += 1
                    else:
                        out = _store_or_queue_duplicate(sid, raw_bytes, res)
                        if out == "duplicate":
                            dup_c += 1
                        else:
                            ok_c += 1
                    prog.progress(idx / len(photos), text=f"Memproses ({idx}/{len(photos)}): {pf.name}")
                prog.empty()
                st.session_state["phone_batch_counter"] = batch_counter + 1
                st.session_state["last_batch_errors"] = failed_notes
                msg = f"Selesai: {ok_c} lembar tersimpan"
                if dup_c:
                    msg += f", {dup_c} duplikat menunggu konfirmasi"
                if err_c:
                    msg += f", {err_c} perlu foto ulang"
                if err_c and ok_c == 0:
                    st.error(msg + ".")
                else:
                    st.success(msg + ".")
                st.rerun()

        if st.session_state.get("last_batch_errors"):
            for note in st.session_state["last_batch_errors"]:
                st.error(f"⚠ {note}")

        with st.expander("Jalur cepat: kamera langsung di browser (1080p)"):
            st.caption(
                "Cocok untuk 1 lembar cepat. Untuk hasil paling tajam dan fokus kamera belakang penuh, "
                "tetap disarankan memakai tombol **Ambil Foto / Galeri** di atas."
            )
            cam_counter = st.session_state.get("cam_counter", 0)
            cam_photo = st.camera_input(
                "Arahkan kamera ke seluruh bingkai hitam LJK",
                resolution="1080p",
                key=f"hp_camera_input_{cam_counter}",
            )
            if cam_photo is not None:
                if st.button("Baca Foto Kamera Ini", key="read_cam_btn", use_container_width=True):
                    raw_bytes = cam_photo.getvalue()
                    digest = hashlib.sha1(raw_bytes).hexdigest()[:8]
                    fname = f"kamera_{len(st.session_state['results']) + 1}_{digest}.jpg"
                    sid = f"cam:{digest}"
                    res = scan_ljk(
                        raw_bytes,
                        filename=fname,
                        sensitivity=sensitivity,
                        calibration=effective_cal_fn(sid),
                        check_quality=True,
                        template_id=template_id,
                    )
                    st.session_state["cam_counter"] = cam_counter + 1
                    if res.error:
                        st.session_state["last_batch_errors"] = [f"**{fname}:** {res.error}"]
                        st.error(f"Foto belum memenuhi syarat: {res.error}")
                    else:
                        st.session_state["last_batch_errors"] = []
                        _store_or_queue_duplicate(sid, raw_bytes, res)
                        st.success(f"Lembar ke-{len(st.session_state['results'])} tersimpan.")
                        st.rerun()

    elif mode == "Upload File":
        st.caption("Untuk hasil scan dari mesin scanner (`.tif`, `.tiff`, `.png`, `.jpg`).")
        uploaded = st.file_uploader(
            "Pilih satu atau beberapa file hasil scan",
            type=["tif", "tiff", "png", "jpg", "jpeg", "bmp", "webp"],
            accept_multiple_files=True,
            key="flatbed_file_uploader",
        )
        if uploaded:
            if st.button(f"Baca {len(uploaded)} File Scan", type="primary", use_container_width=True):
                prog = st.progress(0.0, text="Memproses file scan...")
                ok_c, err_c, dup_c = 0, 0, 0
                for idx, uf in enumerate(uploaded, start=1):
                    raw_bytes = uf.getvalue()
                    digest = hashlib.sha1(raw_bytes).hexdigest()[:10]
                    sid = f"file:{digest}:{uf.name}"
                    res = scan_ljk(
                        raw_bytes,
                        filename=uf.name,
                        sensitivity=sensitivity,
                        calibration=effective_cal_fn(sid),
                        template_id=template_id,
                    )
                    if res.error:
                        st.session_state["raw_cache"][sid] = raw_bytes
                        st.session_state["results"][sid] = res
                        err_c += 1
                    else:
                        out = _store_or_queue_duplicate(sid, raw_bytes, res)
                        if out == "duplicate":
                            dup_c += 1
                        else:
                            ok_c += 1
                    prog.progress(idx / len(uploaded), text=f"Membaca ({idx}/{len(uploaded)}): {uf.name}")
                prog.empty()
                st.success(f"Selesai memproses {ok_c} lembar ({err_c} gagal, {dup_c} duplikat).")
                st.rerun()

    else:  # Google Drive
        secret_folder = get_secret_drive_folder_id(st.secrets)
        sa_info = get_service_account_info(st.secrets)
        if sa_info and secret_folder:
            st.success("✓ Terhubung ke folder Google Drive privat panitia.")
            target_folder = secret_folder
        else:
            if not sa_info:
                st.info(
                    "Mode Google Drive privat belum dikonfigurasi di `st.secrets`. "
                    "Masukkan link/ID folder di bawah hanya jika menggunakan folder sementara."
                )
            target_folder = st.text_input(
                "Link atau ID Folder Google Drive",
                value=st.session_state.get("drive_url", ""),
                placeholder="Tempel link atau ID folder Google Drive...",
                key="drive_url_input",
            ).strip()
            st.session_state["drive_url"] = target_folder

        if st.button("Ambil & Baca File Baru dari Drive", type="primary", use_container_width=True):
            if not target_folder:
                st.error("Masukkan link atau ID folder Google Drive terlebih dahulu.")
            else:
                try:
                    files = list_folder_files(target_folder, sa_info=sa_info)
                    if not files:
                        st.warning("Tidak ada file gambar LJK ditemukan di folder tersebut.")
                    else:
                        ok_c, err_c, dup_c = _sync_drive_batch(
                            files, sensitivity, effective_cal_fn, force_rescan=False, template_id=template_id
                        )
                        if ok_c == 0 and err_c == 0 and dup_c == 0:
                            st.info(f"Semua {len(files)} file di folder sudah terbaca sebelumnya.")
                        else:
                            st.success(
                                f"Selesai: {ok_c} lembar baru tersimpan ({err_c} gagal, {dup_c} duplikat)."
                            )
                            st.rerun()
                except Exception as exc:
                    st.error(f"Tidak dapat mengakses Google Drive: {exc}")

        with st.expander("Pengaturan lanjutan Google Drive"):
            auto_poll = st.toggle("Cek file baru otomatis", value=False, key="drive_auto_poll")
            poll_sec = st.selectbox(
                "Interval pengecekan",
                options=[15, 30, 60],
                format_func=lambda s: f"Setiap {s} detik",
                index=1,
                disabled=not auto_poll,
            )
            if auto_poll and target_folder:
                @st.fragment(run_every=poll_sec)
                def _drive_poll() -> None:
                    try:
                        files = list_folder_files(target_folder, sa_info=sa_info)
                        ok_c, _, _ = _sync_drive_batch(
                            files, sensitivity, effective_cal_fn, force_rescan=False, template_id=template_id
                        )
                        if ok_c:
                            st.caption(f"✓ {ok_c} file baru otomatis dibaca.")
                    except Exception as exc:
                        st.caption(f"⚠ Gagal cek otomatis: {exc}")

                _drive_poll()

    # Pratinjau lembar terakhir yang baru dibaca (mode beruntun)
    last_id = st.session_state.get("last_scanned_id")
    if last_id and last_id in st.session_state["results"]:
        last_res: OMRResult = st.session_state["results"][last_id]
        st.divider()
        st.markdown(
            f"**Lembar ke-{len(st.session_state['results'])} tersimpan:** `{last_res.filename}`"
        )
        if last_res.error:
            st.error(f"Gagal membaca lembar ini: {last_res.error}")
        else:
            st.markdown(
                f"Nama: **{last_res.nama or '-'}** · No. Peserta: **{last_res.nopes or '-'}** · "
                f"Kelas: **{last_res.kelas or '-'}** · Mapel: **{last_res.mapel or '-'}** · "
                f"Terjawab: **{last_res.terjawab}**"
            )
            if last_res.warnings:
                st.warning("⚠ Perlu dicek: " + "; ".join(last_res.warnings))
            if last_res.overlay_png:
                with st.expander("Lihat pratinjau bulatan terbaca", expanded=False):
                    st.image(last_res.overlay_png, use_container_width=True)

    # Aksi sekunder (terpisah & pakai konfirmasi agar tidak terhapus tidak sengaja)
    if st.session_state["results"]:
        st.divider()
        if st.button("Lanjut ke Langkah 3 · Lihat & Unduh Hasil →", use_container_width=True):
            st.session_state["current_step"] = "results"
            st.rerun()

        with st.expander("Tindakan lainnya (Scan ulang / Hapus semua)"):
            st.caption("Tindakan di bawah memengaruhi seluruh lembar yang sudah terbaca.")
            c_sec1, c_sec2 = st.columns(2)
            with c_sec1:
                if st.button("Scan Ulang Semua", key="ask_rescan_all", use_container_width=True):
                    st.session_state["confirm_action"] = "rescan_all"
            with c_sec2:
                if st.button("Bersihkan Semua Hasil", key="ask_clear_all", use_container_width=True):
                    st.session_state["confirm_action"] = "clear_all"

            pending_act = st.session_state.get("confirm_action")
            if pending_act == "rescan_all":
                st.warning("Scan ulang semua lembar? Perubahan edit manual pada lembar akan direset.")
                y1, y2 = st.columns(2)
                with y1:
                    if st.button("Ya, Scan Ulang", key="yes_rescan_all", type="primary", use_container_width=True):
                        cnt = rescan_fn(sensitivity)
                        st.session_state["confirm_action"] = None
                        st.success(f"{cnt} lembar selesai di-scan ulang.")
                        st.rerun()
                with y2:
                    if st.button("Batal", key="no_rescan_all", use_container_width=True):
                        st.session_state["confirm_action"] = None
                        st.rerun()
            elif pending_act == "clear_all":
                st.warning("Hapus semua hasil scan dari sesi ini? Data yang belum diunduh akan hilang.")
                y1, y2 = st.columns(2)
                with y1:
                    if st.button("Ya, Hapus Semua", key="yes_clear_all", type="primary", use_container_width=True):
                        st.session_state["results"] = {}
                        st.session_state["raw_cache"] = {}
                        st.session_state["last_scanned_id"] = None
                        st.session_state["pending_duplicates"] = []
                        st.session_state["manual_key_map"] = {}
                        st.session_state["confirm_action"] = None
                        st.rerun()
                with y2:
                    if st.button("Batal", key="no_clear_all", use_container_width=True):
                        st.session_state["confirm_action"] = None
                        st.rerun()
