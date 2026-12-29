"""Engine pencocokan multi-kunci otomatis, koreksi skor, dan analisis butir soal."""

from __future__ import annotations

from typing import Iterable, Sequence

import pandas as pd

from omr.engine import OMRResult
from scoring.models import (
    AnswerKey,
    GradeResult,
    MAX_QUESTIONS,
    ScoringConfig,
    VALID_OPTIONS,
    VALID_OPTION_SET,
)


def match_answer_key(
    result: OMRResult,
    keys: Sequence[AnswerKey],
    manual_key_id: str | None = None,
) -> tuple[AnswerKey | None, str]:
    """Cocokkan lembar LJK dengan daftar kunci jawaban.

    Mengembalikan (key, status):
    - "manual": pengguna memilih kunci secara eksplisit
    - "matched": cocok tepat 1 kunci (Mapel + Kelas)
    - "ambiguous": lebih dari 1 kunci cocok (misal beda Paket) — user harus memilih
    - "unmatched": tidak ada kunci yang cocok — JANGAN dinilai diam-diam
    - "no_keys": belum ada kunci jawaban
    """
    if not keys:
        return None, "no_keys"

    if manual_key_id:
        for k in keys:
            if k.key_id == manual_key_id:
                return k, "manual"

    sheet_mapel = (result.mapel or "").strip().upper()
    sheet_kelas = (result.kelas or "").strip().upper()

    if not sheet_mapel:
        return None, "unmatched"

    # 1. Cocokkan Mapel (wajib cocok bila kunci memiliki Mapel)
    by_mapel = [k for k in keys if (k.mapel or "").strip().upper() == sheet_mapel]
    if not by_mapel:
        return None, "unmatched"

    # 2. Persempit dengan Kelas: cocok persis atau kunci yang berlaku untuk semua kelas (kelas == "")
    exact_kelas = [k for k in by_mapel if sheet_kelas and k.kelas.strip().upper() == sheet_kelas]
    wildcard_kelas = [k for k in by_mapel if not k.kelas.strip()]

    candidates = exact_kelas if exact_kelas else wildcard_kelas
    if not candidates:
        return None, "unmatched"

    if len(candidates) == 1:
        return candidates[0], "matched"

    return None, "ambiguous"


def grade_with_answer_key(result: OMRResult, key: AnswerKey) -> GradeResult:
    """Koreksi satu OMRResult menggunakan AnswerKey (mendukung bonus, multi-benar, KKM)."""
    q_nums = key.active_question_numbers()
    total_soal = len(q_nums)

    benar = 0
    salah = 0
    kosong = 0
    ganda = 0
    bonus = 0
    status_per_soal = [""] * MAX_QUESTIONS

    for q_num in q_nums:
        idx = q_num - 1
        if q_num in key.bonus_questions:
            benar += 1
            bonus += 1
            status_per_soal[idx] = "BONUS"
            continue

        expected_set = key.answers.get(q_num, set())
        student_ans = (result.jawaban[idx] if idx < len(result.jawaban) else "").strip().upper()
        if not student_ans:
            kosong += 1
            status_per_soal[idx] = "K"
        elif "/" in student_ans:
            ganda += 1
            salah += 1
            status_per_soal[idx] = "G"
        elif student_ans in expected_set:
            benar += 1
            status_per_soal[idx] = "B"
        else:
            salah += 1
            status_per_soal[idx] = "S"

    cfg = key.scoring
    if total_soal == 0:
        nilai = 0.0
    elif cfg.mode == "custom":
        nilai = round(
            benar * cfg.correct_points
            + salah * cfg.wrong_points
            + kosong * cfg.blank_points,
            2,
        )
    else:
        nilai = round((benar / total_soal) * 100.0, 2)

    return GradeResult(
        total_soal=total_soal,
        benar=benar,
        salah=salah,
        kosong=kosong,
        ganda=ganda,
        nilai=nilai,
        status_per_soal=status_per_soal,
        bonus=bonus,
        kkm=key.kkm,
        tuntas=nilai >= key.kkm,
        key_id=key.key_id,
        key_label=key.label,
    )


def grade_sheet(
    result: OMRResult,
    answer_key: dict[int, str] | AnswerKey,
    config: ScoringConfig | None = None,
) -> GradeResult:
    """Kompatibel v1 (dict[int, str]) sekaligus v2 (AnswerKey)."""
    if isinstance(answer_key, AnswerKey):
        return grade_with_answer_key(result, answer_key)

    parsed_answers = {
        int(k): {str(v).strip().upper()}
        for k, v in answer_key.items()
        if 1 <= int(k) <= MAX_QUESTIONS and str(v).strip().upper() in VALID_OPTION_SET
    }
    temp_key = AnswerKey(
        mapel=result.mapel or "UMUM",
        num_questions=max(parsed_answers.keys(), default=40),
        answers=parsed_answers,
        scoring=config or ScoringConfig(),
    )
    return grade_with_answer_key(result, temp_key)


def build_item_analysis(
    results: Iterable[OMRResult],
    answer_key: dict[int, str] | AnswerKey,
) -> pd.DataFrame:
    """Buat tabel analisis butir soal lengkap dengan % Benar dan sebaran pilihan A–E."""
    if isinstance(answer_key, AnswerKey):
        q_nums = answer_key.active_question_numbers()
        bonus_set = answer_key.bonus_questions
        ans_sets = answer_key.answers
    else:
        ans_sets = {
            int(k): {str(v).strip().upper()}
            for k, v in sorted(answer_key.items())
            if 1 <= int(k) <= MAX_QUESTIONS and str(v).strip().upper() in VALID_OPTION_SET
        }
        q_nums = sorted(ans_sets.keys())
        bonus_set = set()

    items = [r for r in results if not r.error]
    total_students = len(items)

    rows = []
    for q_num in q_nums:
        idx = q_num - 1
        is_bonus = q_num in bonus_set
        expected_set = ans_sets.get(q_num, set())
        kunci_label = "BONUS" if is_bonus else ",".join(sorted(expected_set))

        c_benar = 0
        c_salah = 0
        c_kosong = 0
        dist = {opt: 0 for opt in VALID_OPTIONS}
        c_ganda = 0

        for r in items:
            ans = (r.jawaban[idx] if idx < len(r.jawaban) else "").strip().upper()
            if not ans:
                c_kosong += 1
                if is_bonus:
                    c_benar += 1
            elif "/" in ans:
                c_ganda += 1
                if is_bonus:
                    c_benar += 1
                else:
                    c_salah += 1
            else:
                if ans in dist:
                    dist[ans] += 1
                if is_bonus or ans in expected_set:
                    c_benar += 1
                else:
                    c_salah += 1

        pct = round((c_benar / total_students) * 100.0, 1) if total_students else 0.0
        rows.append(
            {
                "No": q_num,
                "Kunci": kunci_label,
                "% Benar": pct,
                "Benar": c_benar,
                "Salah": c_salah,
                "Kosong": c_kosong,
                "A": dist["A"],
                "B": dist["B"],
                "C": dist["C"],
                "D": dist["D"],
                "E": dist["E"],
                "Ganda": c_ganda,
            }
        )
    return pd.DataFrame(rows)
