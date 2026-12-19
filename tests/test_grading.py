"""Unit tests untuk parser kunci jawaban dan engine koreksi LJK."""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from grading import (
    ScoringConfig,
    build_item_analysis,
    build_key_template_excel,
    grade_sheet,
    parse_answer_key_file,
    parse_text_key,
)
from omr_engine import OMRResult


def test_parse_text_formats() -> None:
    assert parse_text_key("ABCDE") == {1: "A", 2: "B", 3: "C", 4: "D", 5: "E"}
    assert parse_text_key("A B C D E") == {1: "A", 2: "B", 3: "C", 4: "D", 5: "E"}
    assert parse_text_key("1. A\n2. B\n3) C\n4: D\n5 E") == {
        1: "A",
        2: "B",
        3: "C",
        4: "D",
        5: "E",
    }


def test_parse_excel_csv_json_and_template() -> None:
    # Template Excel -> isi -> parse ulang
    tpl_bytes = build_key_template_excel(10)
    df = pd.read_excel(io.BytesIO(tpl_bytes))
    assert list(df.columns) == ["No", "Kunci"]
    assert len(df) == 10
    df["Kunci"] = list("ABCDEABCDE")
    buf = io.BytesIO()
    df.to_excel(buf, index=False)
    parsed_xlsx = parse_answer_key_file(buf.getvalue(), "kunci.xlsx")
    assert parsed_xlsx == {i + 1: ch for i, ch in enumerate("ABCDEABCDE")}

    # CSV titik koma (khas Excel Indonesia)
    csv_bytes = "No;Kunci\n1;A\n2;C\n3;E\n".encode("utf-8")
    assert parse_answer_key_file(csv_bytes, "kunci.csv") == {1: "A", 2: "C", 3: "E"}

    # CSV horizontal
    horiz_csv = "1,2,3,4,5\nA,B,C,D,E\n".encode("utf-8")
    assert parse_answer_key_file(horiz_csv, "horiz.csv") == {
        1: "A",
        2: "B",
        3: "C",
        4: "D",
        5: "E",
    }

    # JSON dict & list
    json_dict = json.dumps({"1": "A", "2": "B"}).encode("utf-8")
    assert parse_answer_key_file(json_dict, "kunci.json") == {1: "A", 2: "B"}
    json_list = json.dumps(["D", "E", "A"]).encode("utf-8")
    assert parse_answer_key_file(json_list, "kunci_list.json") == {1: "D", 2: "E", 3: "A"}


def test_grade_sheet_scale_100_and_custom() -> None:
    key = {1: "A", 2: "B", 3: "C", 4: "D", 5: "E"}
    # Siswa: 1=A (benar), 2=C (salah), 3="" (kosong), 4=A/D (ganda -> salah), 5=E (benar)
    answers = ["A", "C", "", "A/D", "E"] + [""] * 55
    sheet = OMRResult(
        filename="siswa1.tif",
        nama="BUDI",
        nopes="1234567890",
        kelas="ULA",
        mapel="HADIST",
        jawaban=answers,
        terjawab=4,
    )

    g_100 = grade_sheet(sheet, key, ScoringConfig(mode="scale_100"))
    assert g_100.total_soal == 5
    assert g_100.benar == 2
    assert g_100.salah == 2
    assert g_100.kosong == 1
    assert g_100.ganda == 1
    assert g_100.nilai == 40.0
    assert g_100.status_per_soal[:5] == ["B", "S", "K", "G", "B"]

    g_custom = grade_sheet(
        sheet,
        key,
        ScoringConfig(mode="custom", correct_points=4.0, wrong_points=-1.0, blank_points=0.0),
    )
    assert g_custom.nilai == 6.0  # 2*4 + 2*(-1) + 1*0 = 6.0

    analysis = build_item_analysis([sheet], key)
    assert list(analysis["No"]) == [1, 2, 3, 4, 5]
    assert list(analysis["% Benar"]) == [100.0, 0.0, 0.0, 0.0, 100.0]


if __name__ == "__main__":
    test_parse_text_formats()
    test_parse_excel_csv_json_and_template()
    test_grade_sheet_scale_100_and_custom()
    print("All grading tests passed!")
