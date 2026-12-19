"""Skrip verifikasi batch untuk menguji akurasi OMR pada folder gambar LJK."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from omr_engine import scan_ljk


def verify_folder(samples_dir: Path, out_dir: Path | None = None) -> int:
    images = sorted(
        p
        for p in samples_dir.iterdir()
        if p.is_file() and p.suffix.lower() in {".tif", ".tiff", ".png", ".jpg", ".jpeg"}
    )
    if not images:
        print(f"Tidak ada gambar ditemukan di {samples_dir}")
        return 1

    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)

    failed = 0
    for img_path in images:
        res = scan_ljk(img_path.read_bytes(), filename=img_path.name)
        print(
            f"{img_path.name}: nama={res.nama!r} | nopes={res.nopes!r} | "
            f"kelas={res.kelas!r} | mapel={res.mapel!r} | terjawab={res.terjawab} | "
            f"warnings={res.warnings}"
        )
        if res.error:
            failed += 1
        if out_dir is not None and res.overlay_png:
            (out_dir / f"{img_path.stem}_overlay.png").write_bytes(res.overlay_png)

        if img_path.name == "sample1.tif":
            assert res.nopes == "1115588168", f"Unexpected nopes: {res.nopes}"
            assert res.kelas == "ULA", f"Unexpected kelas: {res.kelas}"
            assert res.mapel == "QUR'AN - HADIST", f"Unexpected mapel: {res.mapel}"
            assert res.terjawab == 40, f"Unexpected terjawab: {res.terjawab}"

        if img_path.name == "sample2.tif":
            assert res.nama == "YARDAN GHIBTA M H", f"Unexpected nama: {res.nama}"
            assert res.nopes == "1115588167", f"Unexpected nopes: {res.nopes}"
            assert res.kelas == "ULA", f"Unexpected kelas: {res.kelas}"
            assert res.mapel == "HADIST", f"Unexpected mapel: {res.mapel}"
            assert res.terjawab == 40, f"Unexpected terjawab: {res.terjawab}"
            assert res.jawaban[9] == "C", f"Q10 expected C, got {res.jawaban[9]}"
            assert res.jawaban[36] == "C", f"Q37 expected C, got {res.jawaban[36]}"
            assert all(a == "" for a in res.jawaban[40:]), "Q41-Q60 harus kosong"

    print(f"\nSelesai menguji {len(images)} file (error={failed}).")
    return 1 if failed else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Verifikasi akurasi OMR pada folder sampel.")
    parser.add_argument("samples_dir", type=Path, help="Folder berisi file scan LJK")
    parser.add_argument("--out", type=Path, default=None, help="Folder output PNG overlay")
    args = parser.parse_args()
    raise SystemExit(verify_folder(args.samples_dir, args.out))
