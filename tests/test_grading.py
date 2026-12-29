"""Unit tests untuk parser kunci jawaban dan engine koreksi LJK."""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import numpy as np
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
from omr_engine import (
    CalibrationConfig,
    OMRResult,
    apply_manual_edits,
    compute_skew_angle,
    detect_and_warp_frame,
    detect_frame_corners,
    render_corners_preview,
    render_grid_calibration_preview,
)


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


def test_apply_manual_edits_and_regrade() -> None:
    orig = OMRResult(
        filename="sample5.tif",
        nama="MWHAMMAD UWAIS AL Q",
        nopes="1115588164",
        kelas="",
        mapel="HADIST",
        jawaban=["A", "B/C", ""] + [""] * 57,
        terjawab=2,
        warnings=["Kelas belum diisi", "Jawaban ganda di no: 2"],
    )
    # Tidak ada perubahan -> tetap objek sama, manually_edited=False
    unchanged = apply_manual_edits(orig)
    assert unchanged is orig
    assert not unchanged.manually_edited

    # Perbaiki nama, kelas, dan jawaban no 2 & 3
    edited = apply_manual_edits(
        orig,
        nama="  muhammad   uwais al q ",
        kelas="ula",
        jawaban_updates={2: "b", 3: "C"},
    )
    assert edited.manually_edited is True
    assert edited.nama == "MUHAMMAD UWAIS AL Q"
    assert edited.kelas == "ULA"
    assert edited.jawaban[:3] == ["A", "B", "C"]
    assert edited.terjawab == 3
    assert edited.warnings == []

    # Cek koreksi otomatis setelah edit
    grade = grade_sheet(edited, {1: "A", 2: "B", 3: "C"}, ScoringConfig(mode="scale_100"))
    assert grade.benar == 3
    assert grade.nilai == 100.0


def test_calibration_corners_skew_and_previews() -> None:
    # Uji perhitungan sudut kemiringan
    flat_corners = np.array([[100, 100], [1100, 100], [1100, 1500], [100, 1500]], dtype="float32")
    assert compute_skew_angle(flat_corners) == 0.0

    tilted_corners = np.array([[100, 100], [1100, 120], [1080, 1520], [80, 1500]], dtype="float32")
    skew = compute_skew_angle(tilted_corners)
    assert 1.0 < skew < 1.3, f"Unexpected skew: {skew}"

    # Uji fallback deteksi pada gambar kosong + warp dengan kalibrasi custom
    blank = np.full((600, 450), 255, dtype=np.uint8)
    fb_corners, fb_skew, used_fb = detect_frame_corners(blank, allow_fallback=True)
    assert used_fb is True
    assert fb_skew == 0.0
    assert fb_corners.shape == (4, 2)

    cfg = CalibrationConfig(
        custom_corners=((20.0, 20.0), (430.0, 25.0), (425.0, 580.0), (15.0, 575.0)),
        rotation_deg=0.5,
        offset_x=3.0,
        offset_y=-2.0,
        scale_x=1.01,
        scale_y=0.99,
    )
    assert not cfg.is_default()
    warped, info = detect_and_warp_frame(blank, calibration=cfg)
    assert warped.shape == (2780, 2040)
    assert info["image_size"] == (450, 600)

    png_corners = render_corners_preview(blank, fb_corners)
    png_grid = render_grid_calibration_preview(warped)
    assert png_corners[:8] == b"\x89PNG\r\n\x1a\n"
    assert png_grid[:8] == b"\x89PNG\r\n\x1a\n"


if __name__ == "__main__":
    test_parse_text_formats()
    test_parse_excel_csv_json_and_template()
    test_grade_sheet_scale_100_and_custom()
    test_apply_manual_edits_and_regrade()
    test_calibration_corners_skew_and_previews()
    print("All grading & calibration tests passed!")
