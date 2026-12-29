"""Unit test untuk multi-kunci, soal bonus, multi-benar, KKM, pencocokan otomatis, & Excel 3 sheet."""

from __future__ import annotations

import io
import sys
from pathlib import Path

import openpyxl

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from omr.engine import OMRResult
from scoring import (
    AnswerKey,
    ScoringConfig,
    build_excel_workbook_bytes,
    build_item_analysis,
    build_jawaban_dataframe,
    build_nilai_dataframe,
    export_keys_json,
    grade_with_answer_key,
    import_keys_json,
    match_answer_key,
    parse_text_key_extended,
)


def test_multi_key_matching_no_silent_grading() -> None:
    k_hadist_ula = AnswerKey(mapel="HADIST", kelas="ULA", num_questions=5, answers={1: {"A"}})
    k_hadist_x = AnswerKey(mapel="HADIST", kelas="X", num_questions=5, answers={1: {"B"}})
    k_quran_all = AnswerKey(mapel="QUR'AN - HADIST", kelas="", num_questions=5, answers={1: {"C"}})
    keys = [k_hadist_ula, k_hadist_x, k_quran_all]

    s_ula = OMRResult("a.tif", "ALI", "123", "ULA", "HADIST", ["A"] + [""] * 59, 1)
    matched, status = match_answer_key(s_ula, keys)
    assert status == "matched" and matched is k_hadist_ula

    # Mapel tidak cocok -> unmatched (TIDAK dinilai diam-diam!)
    s_fisika = OMRResult("b.tif", "BUDI", "124", "ULA", "FISIKA", ["A"] + [""] * 59, 1)
    matched, status = match_answer_key(s_fisika, keys)
    assert status == "unmatched" and matched is None

    # Wildcard kelas (kelas="") cocok untuk kelas apapun di mapel QUR'AN - HADIST
    s_quran = OMRResult("c.tif", "CITRA", "125", "XII", "QUR'AN - HADIST", ["C"] + [""] * 59, 1)
    matched, status = match_answer_key(s_quran, keys)
    assert status == "matched" and matched is k_quran_all

    # Ambiguous (2 paket pada Mapel & Kelas sama) -> status ambiguous
    k_p1 = AnswerKey(mapel="KIMIA", kelas="X", paket="A", num_questions=5, answers={1: {"A"}})
    k_p2 = AnswerKey(mapel="KIMIA", kelas="X", paket="B", num_questions=5, answers={1: {"B"}})
    s_kimia = OMRResult("d.tif", "DINA", "126", "X", "KIMIA", ["A"] + [""] * 59, 1)
    matched, status = match_answer_key(s_kimia, [k_p1, k_p2])
    assert status == "ambiguous" and matched is None


def test_bonus_multicorrect_kkm_and_json_roundtrip() -> None:
    ans_map, bonus = parse_text_key_extended("1. A\n2. B/C\n3. BONUS\n4. D\n5. E")
    assert ans_map == {1: {"A"}, 2: {"B", "C"}, 4: {"D"}, 5: {"E"}}
    assert bonus == {3}

    key = AnswerKey(
        mapel="HADIST",
        kelas="ULA",
        paket="A",
        num_questions=5,
        answers=ans_map,
        bonus_questions=bonus,
        kkm=75.0,
        scoring=ScoringConfig(mode="scale_100"),
    )

    # Export & import JSON roundtrip
    raw_json = export_keys_json([key])
    restored_list = import_keys_json(raw_json)
    assert len(restored_list) == 1
    restored = restored_list[0]
    assert restored.mapel == "HADIST" and restored.paket == "A"
    assert restored.bonus_questions == {3}
    assert restored.answers[2] == {"B", "C"}

    # Siswa: 1=A(B), 2=C(B krn multi-benar), 3=""(BONUS->B), 4=A(S), 5=E(B) => 4/5 = 80.0 >= 75 (Tuntas)
    sheet = OMRResult("s1.tif", "EKA", "111", "ULA", "HADIST", ["A", "C", "", "A", "E"] + [""] * 55, 4)
    g = grade_with_answer_key(sheet, restored)
    assert g.benar == 4 and g.bonus == 1 and g.salah == 1 and g.kosong == 0
    assert g.nilai == 80.0 and g.tuntas is True

    # Analisis butir & Excel 3 sheet
    analysis_df = build_item_analysis([sheet], restored)
    assert list(analysis_df.columns) == ["No", "Kunci", "% Benar", "Benar", "Salah", "Kosong", "A", "B", "C", "D", "E", "Ganda"]
    assert analysis_df.loc[analysis_df["No"] == 3, "Kunci"].iloc[0] == "BONUS"

    items = [("id1", sheet)]
    nilai_df = build_nilai_dataframe(items, {"id1": g}, {"id1": "matched"})
    jawaban_df = build_jawaban_dataframe(items, max_questions=5)
    xlsx_bytes = build_excel_workbook_bytes(nilai_df, jawaban_df, analysis_df)
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes))
    assert wb.sheetnames == ["Nilai", "Jawaban", "Analisis Butir"]


def test_120_question_key_and_grading() -> None:
    ans_map = {q: {"A"} for q in range(1, 121)}
    key120 = AnswerKey(
        mapel="MATEMATIKA",
        kelas="X",
        num_questions=120,
        answers=ans_map,
        kkm=75.0,
    )
    sheet120 = OMRResult(
        filename="x_exc_ipa001.tif",
        nama="AZZAM SENA PUTRA",
        nopes="930267",
        kelas="X",
        mapel="MATEMATIKA",
        jawaban=["A"] * 90 + ["B"] * 30,
        terjawab=120,
        template_id="mai_120",
    )
    g = grade_with_answer_key(sheet120, key120)
    assert g.total_soal == 120 and g.benar == 90 and g.salah == 30
    assert g.nilai == 75.0 and g.tuntas is True
    j_df = build_jawaban_dataframe([("id120", sheet120)], max_questions=120)
    assert "120" in j_df.columns


if __name__ == "__main__":
    test_multi_key_matching_no_silent_grading()
    test_bonus_multicorrect_kkm_and_json_roundtrip()
    test_120_question_key_and_grading()
    print("All v2 scoring tests passed!")
