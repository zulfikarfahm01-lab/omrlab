"""Ekspor hasil koreksi ke Excel 3 sheet (Nilai, Jawaban, Analisis Butir), CSV, dan JSON."""

from __future__ import annotations

import io
import json
from typing import Mapping, Sequence

import pandas as pd

from omr.engine import OMRResult
from scoring.models import GradeResult


def build_nilai_dataframe(
    items: Sequence[tuple[str, OMRResult]],
    grades_by_id: Mapping[str, GradeResult] | None = None,
    match_status_by_id: Mapping[str, str] | None = None,
) -> pd.DataFrame:
    """Bangun DataFrame ringkas untuk sheet 'Nilai' dan tampilan tabel utama."""
    rows = []
    for sheet_id, r in items:
        grade = grades_by_id.get(sheet_id) if grades_by_id else None
        status_match = (match_status_by_id or {}).get(sheet_id, "")

        if r.error:
            catatan = f"Gagal: {r.error}"
        elif r.warnings:
            catatan = "; ".join(r.warnings)
        elif status_match == "ambiguous":
            catatan = "Lebih dari 1 kunci cocok — pilih kunci"
        elif status_match == "unmatched":
            catatan = "Belum cocok kunci"
        elif r.manually_edited:
            catatan = "OK (Diedit manual)"
        else:
            catatan = "OK"

        row: dict[str, object] = {
            "File": r.filename,
            "Nama": r.nama,
            "No. Peserta": r.nopes,
            "Kelas": r.kelas,
            "Mapel": r.mapel,
            "Terjawab": r.terjawab,
        }
        if grade is not None:
            row["Kunci"] = grade.key_label
            row["Benar"] = grade.benar
            row["Salah"] = grade.salah
            row["Kosong"] = grade.kosong
            row["Nilai"] = grade.nilai
            row["Status"] = "Tuntas" if grade.tuntas else "Belum Tuntas"
        elif grades_by_id is not None:
            row["Kunci"] = "-"
            row["Benar"] = None
            row["Salah"] = None
            row["Kosong"] = None
            row["Nilai"] = None
            row["Status"] = "Belum Dinilai"
        row["Catatan"] = catatan
        rows.append(row)
    return pd.DataFrame(rows)


def build_jawaban_dataframe(
    items: Sequence[tuple[str, OMRResult]],
    max_questions: int = 60,
) -> pd.DataFrame:
    """Bangun DataFrame jawaban per nomor soal untuk sheet 'Jawaban'."""
    rows = []
    for _, r in items:
        row: dict[str, object] = {
            "File": r.filename,
            "Nama": r.nama,
            "No. Peserta": r.nopes,
            "Kelas": r.kelas,
            "Mapel": r.mapel,
        }
        for q_idx in range(max_questions):
            row[str(q_idx + 1)] = r.jawaban[q_idx] if q_idx < len(r.jawaban) else ""
        rows.append(row)
    return pd.DataFrame(rows)


def build_excel_workbook_bytes(
    nilai_df: pd.DataFrame,
    jawaban_df: pd.DataFrame,
    analysis_df: pd.DataFrame | None = None,
) -> bytes:
    """Hasilkan file Excel (.xlsx) dengan 3 sheet: Nilai, Jawaban, dan Analisis Butir."""
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        nilai_df.to_excel(writer, index=False, sheet_name="Nilai")
        jawaban_df.to_excel(writer, index=False, sheet_name="Jawaban")
        if analysis_df is not None and not analysis_df.empty:
            analysis_df.to_excel(writer, index=False, sheet_name="Analisis Butir")
        else:
            pd.DataFrame(
                [{"Keterangan": "Belum ada kunci jawaban yang cocok untuk analisis butir."}]
            ).to_excel(writer, index=False, sheet_name="Analisis Butir")
    return buf.getvalue()


def build_results_json_bytes(
    items: Sequence[tuple[str, OMRResult]],
    grades_by_id: Mapping[str, GradeResult] | None = None,
) -> bytes:
    """Hasilkan file JSON lengkap hasil baca & koreksi."""
    payload = []
    for sheet_id, r in items:
        entry = r.to_dict()
        entry["sheet_id"] = sheet_id
        if grades_by_id and sheet_id in grades_by_id:
            g = grades_by_id[sheet_id]
            entry["koreksi"] = {
                "kunci": g.key_label,
                "total_soal": g.total_soal,
                "benar": g.benar,
                "salah": g.salah,
                "kosong": g.kosong,
                "ganda": g.ganda,
                "bonus": g.bonus,
                "nilai": g.nilai,
                "kkm": g.kkm,
                "tuntas": g.tuntas,
            }
        payload.append(entry)
    return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
