"""Tes regresi untuk memastikan hasil baca OMR scan flatbed tidak berubah setelah refactor.

Menjalankan perbandingan field-by-field (Nama, Nopes, Kelas, Mapel, seluruh 60 jawaban,
dan warnings) terhadap snapshot baseline yang disimpan bersama folder sampel privat
(di luar repository Git agar data siswa tidak pernah ter-commit).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from omr.engine import scan_ljk

DEFAULT_SAMPLES_DIR = Path(
    os.environ.get(
        "LJK_SAMPLES_DIR",
        r"C:\Users\Hype\.gemini\antigravity\brain\141ef849-d866-42e2-8a5d-e846d94e6a88\scratch\samples",
    )
)


def run_regression(samples_dir: Path = DEFAULT_SAMPLES_DIR) -> int:
    snapshot_path = samples_dir / "flatbed_snapshot.json"
    if not snapshot_path.exists():
        print(f"SKIP: Snapshot regresi tidak ditemukan di {snapshot_path}")
        return 0

    expected_map: dict[str, dict] = json.loads(snapshot_path.read_text(encoding="utf-8"))
    checked = 0
    for fname, exp in sorted(expected_map.items()):
        img_path = samples_dir / fname
        assert img_path.exists(), f"File sampel hilang: {img_path}"
        res = scan_ljk(img_path.read_bytes(), filename=fname, render_overlay=False)
        assert res.error is None, f"{fname}: error tidak terduga: {res.error}"
        assert res.nama == exp["nama"], f"{fname}: nama {res.nama!r} != {exp['nama']!r}"
        assert res.nopes == exp["nopes"], f"{fname}: nopes {res.nopes!r} != {exp['nopes']!r}"
        assert res.kelas == exp["kelas"], f"{fname}: kelas {res.kelas!r} != {exp['kelas']!r}"
        assert res.mapel == exp["mapel"], f"{fname}: mapel {res.mapel!r} != {exp['mapel']!r}"
        assert res.terjawab == exp["terjawab"], (
            f"{fname}: terjawab {res.terjawab} != {exp['terjawab']}"
        )
        assert res.jawaban == exp["jawaban"], f"{fname}: perbedaan jawaban terdeteksi"
        assert res.warnings == exp["warnings"], (
            f"{fname}: warnings {res.warnings!r} != {exp['warnings']!r}"
        )
        checked += 1

    print(f"PASSED: Tes regresi flatbed lulus 100% pada {checked} lembar scan.")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Jalankan tes regresi scan flatbed.")
    parser.add_argument("--samples-dir", type=Path, default=DEFAULT_SAMPLES_DIR)
    args = parser.parse_args()
    raise SystemExit(run_regression(args.samples_dir))
