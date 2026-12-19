"""Parser kunci jawaban (Excel/CSV/TXT/JSON) dan engine koreksi otomatis LJK."""

from __future__ import annotations

import csv
import io
import json
import re
from dataclasses import dataclass
from typing import Iterable

import pandas as pd

from omr_engine import OMRResult

VALID_OPTIONS = {"A", "B", "C", "D", "E"}
MAX_QUESTIONS = 60


@dataclass(frozen=True)
class ScoringConfig:
    """Pengaturan skema penilaian."""

    mode: str = "scale_100"  # "scale_100" atau "custom"
    correct_points: float = 4.0
    wrong_points: float = -1.0
    blank_points: float = 0.0


@dataclass(frozen=True)
class GradeResult:
    """Hasil koreksi satu lembar LJK terhadap kunci jawaban."""

    total_soal: int
    benar: int
    salah: int
    kosong: int
    ganda: int
    nilai: float
    status_per_soal: list[str]  # panjang 60: "B", "S", "K", "G", atau "" (tidak ada di kunci)


def normalize_answer_key(raw_key: dict[int, str]) -> dict[int, str]:
    """Validasi dan normalisasi kunci jawaban {nomor_1_based: 'A'..'E'}."""
    cleaned: dict[int, str] = {}
    for q_num, ans in raw_key.items():
        if not (1 <= int(q_num) <= MAX_QUESTIONS):
            continue
        letter = str(ans or "").strip().upper()
        if letter in VALID_OPTIONS:
            cleaned[int(q_num)] = letter
    return dict(sorted(cleaned.items()))


def parse_text_key(text: str) -> dict[int, str]:
    """Parse kunci jawaban dari teks bebas.

    Format yang didukung:
    - Baris bernomor: '1. A', '1) B', '1: C', '1 A', '1,A'
    - Daftar dipisah spasi/koma/baris: 'A B C D E' atau 'A,B,C,D'
    - String berurutan: 'ABCDEABCDE...'
    """
    raw = (text or "").strip()
    if not raw:
        raise ValueError("Teks kunci jawaban masih kosong.")

    # Cek format bernomor eksplisit per baris (mis. "1. A", "2) B", "3: C", "4 D")
    numbered_matches = re.findall(
        r"(?:^|[\n;])\s*(\d{1,2})\s*[.):,\-\t ]+\s*([A-Ea-e])\b",
        raw,
    )
    if numbered_matches and len(numbered_matches) >= max(3, len(raw.splitlines()) // 2):
        key = {int(num): ans.upper() for num, ans in numbered_matches}
        normalized = normalize_answer_key(key)
        if normalized:
            return normalized

    # Format deret huruf: pisahkan token atau ambil huruf A-E berurutan
    tokens = [t.strip().upper() for t in re.split(r"[\s,;|\t]+", raw) if t.strip()]
    if tokens and all(t in VALID_OPTIONS for t in tokens):
        return normalize_answer_key({idx + 1: t for idx, t in enumerate(tokens)})

    # Jika 1 string rapat tanpa spasi seperti "ABCDE..."
    compact = re.sub(r"[^A-Za-z]", "", raw).upper()
    if compact and all(ch in VALID_OPTIONS for ch in compact):
        return normalize_answer_key({idx + 1: ch for idx, ch in enumerate(compact)})

    raise ValueError(
        "Format teks kunci tidak dikenali. Gunakan format '1. A' per baris, "
        "'A B C D ...', atau 'ABCD...'."
    )


def _parse_dataframe_key(df: pd.DataFrame) -> dict[int, str]:
    """Parse kunci jawaban dari DataFrame (Excel/CSV) baik format vertikal maupun horizontal."""
    if df.empty:
        raise ValueError("File kunci jawaban kosong.")

    # Bersihkan nama kolom
    cols_lower = [str(c).strip().lower() for c in df.columns]

    # 1) Cek format vertikal dengan header eksplisit: (No/Nomor/Soal) & (Kunci/Jawaban)
    no_col_idx = None
    ans_col_idx = None
    for idx, cname in enumerate(cols_lower):
        if cname in {"no", "nomor", "no.", "no_soal", "soal", "number"} and no_col_idx is None:
            no_col_idx = idx
        if cname in {"kunci", "jawaban", "answer", "key", "kunci_jawaban"} and ans_col_idx is None:
            ans_col_idx = idx

    if no_col_idx is not None and ans_col_idx is not None:
        parsed: dict[int, str] = {}
        for _, row in df.iterrows():
            raw_no = row.iloc[no_col_idx]
            raw_ans = row.iloc[ans_col_idx]
            if pd.isna(raw_no) or pd.isna(raw_ans):
                continue
            try:
                q_num = int(float(str(raw_no).strip()))
            except ValueError:
                continue
            letter = str(raw_ans).strip().upper()
            if letter in VALID_OPTIONS:
                parsed[q_num] = letter
        if parsed:
            return normalize_answer_key(parsed)

    # 2) Cek format horizontal: header kolom adalah angka 1..60, baris pertama adalah A..E
    numeric_cols: list[tuple[int, int]] = []
    for idx, cname in enumerate(cols_lower):
        if re.fullmatch(r"\d{1,2}", cname):
            num = int(cname)
            if 1 <= num <= MAX_QUESTIONS:
                numeric_cols.append((idx, num))
    if len(numeric_cols) >= 5:
        first_row = df.iloc[0]
        parsed = {}
        for col_idx, q_num in numeric_cols:
            val = first_row.iloc[col_idx]
            if pd.notna(val):
                letter = str(val).strip().upper()
                if letter in VALID_OPTIONS:
                    parsed[q_num] = letter
        if parsed:
            return normalize_answer_key(parsed)

    # 3) Fallback vertikal tanpa header standar: 2 kolom pertama (angka, huruf A-E)
    if df.shape[1] >= 2:
        parsed = {}
        # Cek juga baris header jika file tidak punya header (mis. baris 1 = 1, A)
        candidates = [tuple(df.columns[:2])] + [
            (row.iloc[0], row.iloc[1]) for _, row in df.iterrows()
        ]
        for raw_no, raw_ans in candidates:
            if pd.isna(raw_no) or pd.isna(raw_ans):
                continue
            try:
                q_num = int(float(str(raw_no).strip()))
            except ValueError:
                continue
            letter = str(raw_ans).strip().upper()
            if letter in VALID_OPTIONS:
                parsed[q_num] = letter
        if parsed:
            return normalize_answer_key(parsed)

    # 4) Fallback 1 kolom berisi daftar huruf A-E berurutan
    if df.shape[1] == 1:
        vals = [str(v).strip().upper() for v in df.iloc[:, 0].dropna().tolist()]
        if vals and all(v in VALID_OPTIONS for v in vals):
            return normalize_answer_key({idx + 1: v for idx, v in enumerate(vals)})

    raise ValueError(
        "Struktur tabel kunci jawaban tidak dikenali. "
        "Gunakan kolom 'No' dan 'Kunci' (atau unduh Template Excel yang tersedia)."
    )


def parse_answer_key_file(file_bytes: bytes, filename: str) -> dict[int, str]:
    """Muat kunci jawaban dari file .xlsx, .xls, .csv, .txt, atau .json."""
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""

    if ext in {"xlsx", "xls"}:
        df = pd.read_excel(io.BytesIO(file_bytes))
        return _parse_dataframe_key(df)

    if ext == "csv":
        text = file_bytes.decode("utf-8-sig", errors="replace")
        # Deteksi delimiter (koma atau titik koma khas Excel Indonesia)
        try:
            dialect = csv.Sniffer().sniff(text[:2048], delimiters=",;\t")
            sep = dialect.delimiter
        except csv.Error:
            sep = ";" if text.count(";") > text.count(",") else ","
        df = pd.read_csv(io.StringIO(text), sep=sep)
        return _parse_dataframe_key(df)

    if ext == "json":
        data = json.loads(file_bytes.decode("utf-8-sig"))
        if isinstance(data, list):
            return normalize_answer_key({idx + 1: str(v) for idx, v in enumerate(data)})
        if isinstance(data, dict):
            # Mendukung langsung {"1": "A", ...} atau hasil ekspor {"jawaban": {"1": "A", ...}}
            target = data["jawaban"] if isinstance(data.get("jawaban"), dict) else data
            parsed: dict[int, str] = {}
            for k, v in target.items():
                try:
                    parsed[int(str(k).strip())] = str(v)
                except ValueError:
                    continue
            normalized = normalize_answer_key(parsed)
            if normalized:
                return normalized
        raise ValueError("Format JSON kunci jawaban harus berupa list ['A','B',...] atau objek {'1':'A',...}.")

    if ext == "txt":
        return parse_text_key(file_bytes.decode("utf-8-sig", errors="replace"))

    raise ValueError(f"Ekstensi file kunci '.{ext}' belum didukung. Gunakan .xlsx, .csv, .txt, atau .json.")


def build_key_template_excel(num_questions: int = 40) -> bytes:
    """Buat file template Excel (.xlsx) siap isi untuk kunci jawaban."""
    n = max(1, min(MAX_QUESTIONS, int(num_questions)))
    df = pd.DataFrame({"No": list(range(1, n + 1)), "Kunci": [""] * n})
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Kunci_Jawaban")
    return buf.getvalue()


def grade_sheet(
    result: OMRResult,
    answer_key: dict[int, str],
    config: ScoringConfig | None = None,
) -> GradeResult:
    """Koreksi satu OMRResult terhadap kunci jawaban."""
    cfg = config or ScoringConfig()
    clean_key = normalize_answer_key(answer_key)
    total_soal = len(clean_key)

    benar = 0
    salah = 0
    kosong = 0
    ganda = 0
    status_per_soal = [""] * MAX_QUESTIONS

    for q_num, expected in clean_key.items():
        idx = q_num - 1
        student_ans = (result.jawaban[idx] if idx < len(result.jawaban) else "").strip().upper()
        if not student_ans:
            kosong += 1
            status_per_soal[idx] = "K"
        elif "/" in student_ans:
            ganda += 1
            salah += 1
            status_per_soal[idx] = "G"
        elif student_ans == expected:
            benar += 1
            status_per_soal[idx] = "B"
        else:
            salah += 1
            status_per_soal[idx] = "S"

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
    )


def build_item_analysis(
    results: Iterable[OMRResult],
    answer_key: dict[int, str],
) -> pd.DataFrame:
    """Buat tabel analisis butir soal (jumlah benar/salah/kosong & % benar per nomor)."""
    clean_key = normalize_answer_key(answer_key)
    items = [r for r in results if not r.error]
    total_students = len(items)

    rows = []
    for q_num, expected in clean_key.items():
        idx = q_num - 1
        c_benar = 0
        c_salah = 0
        c_kosong = 0
        for r in items:
            ans = (r.jawaban[idx] if idx < len(r.jawaban) else "").strip().upper()
            if not ans:
                c_kosong += 1
            elif "/" not in ans and ans == expected:
                c_benar += 1
            else:
                c_salah += 1
        pct = round((c_benar / total_students) * 100.0, 1) if total_students else 0.0
        rows.append(
            {
                "No": q_num,
                "Kunci": expected,
                "Benar": c_benar,
                "Salah": c_salah,
                "Kosong": c_kosong,
                "% Benar": pct,
            }
        )
    return pd.DataFrame(rows)
