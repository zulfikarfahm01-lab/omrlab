"""Parser & serialisasi kunci jawaban (Excel, CSV, TXT, JSON, multi-kunci)."""

from __future__ import annotations

import csv
import io
import json
import re

import pandas as pd

from scoring.models import AnswerKey, MAX_QUESTIONS, VALID_OPTION_SET


def normalize_answer_key(raw_key: dict[int, str]) -> dict[int, str]:
    """Validasi dan normalisasi kunci jawaban tunggal {nomor_1_based: 'A'..'E'}."""
    cleaned: dict[int, str] = {}
    for q_num, ans in raw_key.items():
        if not (1 <= int(q_num) <= MAX_QUESTIONS):
            continue
        letter = str(ans or "").strip().upper()
        if letter in VALID_OPTION_SET:
            cleaned[int(q_num)] = letter
    return dict(sorted(cleaned.items()))


def normalize_multi_answer_cell(raw_val: str) -> tuple[set[str], bool]:
    """Parse satu sel kunci: 'A', 'A,C', 'A/C', atau 'BONUS'/'DIANULIR'."""
    text = str(raw_val or "").strip().upper()
    if not text or text in {"-", "NONE", "NAN"}:
        return set(), False
    if text in {"BONUS", "DIANULIR", "ANULIR", "*"}:
        return set(), True
    parts = [p.strip() for p in re.split(r"[,/;\s]+", text) if p.strip()]
    opts = {p for p in parts if p in VALID_OPTION_SET}
    return opts, False


def parse_text_key_extended(text: str) -> tuple[dict[int, set[str]], set[int]]:
    """Parse teks kunci (mendukung 1. A, 1. A/C, 2. BONUS, ABCDE ACBDA, atau ABCD...)."""
    raw = (text or "").strip()
    if not raw:
        raise ValueError("Teks kunci jawaban masih kosong.")

    # Format bernomor per baris/item: "1. A", "2) B/C", "3: BONUS", "4 D", "1.A 2.C"
    numbered_matches = re.findall(
        r"(?:^|[\n;\s])(\d{1,3})\s*[.):,\-\t ]+\s*(BONUS|DIANULIR|[A-Ea-e](?:[/,][A-Ea-e])*)\b",
        raw,
        flags=re.IGNORECASE,
    )
    if numbered_matches and len(numbered_matches) >= max(2, len(raw.splitlines()) // 2):
        ans_map: dict[int, set[str]] = {}
        bonus: set[int] = set()
        for num_s, val_s in numbered_matches:
            q_num = int(num_s)
            if not (1 <= q_num <= MAX_QUESTIONS):
                continue
            opts, is_bonus = normalize_multi_answer_cell(val_s)
            if is_bonus:
                bonus.add(q_num)
            elif opts:
                ans_map[q_num] = opts
        if ans_map or bonus:
            return dict(sorted(ans_map.items())), bonus

    # Format token dipisah spasi/koma: bisa "A B C D" atau "ABCDE ACBDA"
    tokens = [t.strip().upper() for t in re.split(r"[\s,;|\t]+", raw) if t.strip()]
    if tokens and all(t in VALID_OPTION_SET or t in {"BONUS", "DIANULIR"} for t in tokens):
        ans_map = {}
        bonus = set()
        for idx, tok in enumerate(tokens[:MAX_QUESTIONS], start=1):
            opts, is_bonus = normalize_multi_answer_cell(tok)
            if is_bonus:
                bonus.add(idx)
            elif opts:
                ans_map[idx] = opts
        return ans_map, bonus

    # Format blok huruf seperti "ABCDE ACBDA" atau "ABCDEABCDE"
    compact = re.sub(r"[^A-Za-z]", "", raw).upper()
    if compact and all(ch in VALID_OPTION_SET for ch in compact):
        ans_map = {idx + 1: {ch} for idx, ch in enumerate(compact[:MAX_QUESTIONS])}
        return ans_map, set()

    raise ValueError(
        "Format teks kunci tidak dikenali. Contoh yang diterima: "
        "'ABCDE ACBDA', '1.A 2.C 3.BONUS', atau satu huruf per baris."
    )


def parse_text_key(text: str) -> dict[int, str]:
    """Wrapper kompatibel v1: kembalikan dict {nomor: 'A'..'E'}."""
    ans_map, _ = parse_text_key_extended(text)
    return {k: sorted(v)[0] for k, v in ans_map.items() if v}


def _parse_dataframe_key_extended(df: pd.DataFrame) -> tuple[dict[int, set[str]], set[int]]:
    if df.empty:
        raise ValueError("File kunci jawaban kosong.")

    cols_lower = [str(c).strip().lower() for c in df.columns]

    no_col_idx = None
    ans_col_idx = None
    for idx, cname in enumerate(cols_lower):
        if cname in {"no", "nomor", "no.", "no_soal", "soal", "number"} and no_col_idx is None:
            no_col_idx = idx
        if cname in {"kunci", "jawaban", "answer", "key", "kunci_jawaban"} and ans_col_idx is None:
            ans_col_idx = idx

    if no_col_idx is not None and ans_col_idx is not None:
        ans_map: dict[int, set[str]] = {}
        bonus: set[int] = set()
        for _, row in df.iterrows():
            raw_no = row.iloc[no_col_idx]
            raw_ans = row.iloc[ans_col_idx]
            if pd.isna(raw_no) or pd.isna(raw_ans):
                continue
            try:
                q_num = int(float(str(raw_no).strip()))
            except ValueError:
                continue
            if not (1 <= q_num <= MAX_QUESTIONS):
                continue
            opts, is_bonus = normalize_multi_answer_cell(str(raw_ans))
            if is_bonus:
                bonus.add(q_num)
            elif opts:
                ans_map[q_num] = opts
        if ans_map or bonus:
            return dict(sorted(ans_map.items())), bonus

    # Format horizontal: header angka 1..120
    numeric_cols: list[tuple[int, int]] = []
    for idx, cname in enumerate(cols_lower):
        if re.fullmatch(r"\d{1,3}", cname):
            num = int(cname)
            if 1 <= num <= MAX_QUESTIONS:
                numeric_cols.append((idx, num))
    if len(numeric_cols) >= 5:
        first_row = df.iloc[0]
        ans_map = {}
        bonus = set()
        for col_idx, q_num in numeric_cols:
            val = first_row.iloc[col_idx]
            if pd.notna(val):
                opts, is_bonus = normalize_multi_answer_cell(str(val))
                if is_bonus:
                    bonus.add(q_num)
                elif opts:
                    ans_map[q_num] = opts
        if ans_map or bonus:
            return dict(sorted(ans_map.items())), bonus

    # Fallback 2 kolom tanpa header standar
    if df.shape[1] >= 2:
        ans_map = {}
        bonus = set()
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
            if not (1 <= q_num <= MAX_QUESTIONS):
                continue
            opts, is_bonus = normalize_multi_answer_cell(str(raw_ans))
            if is_bonus:
                bonus.add(q_num)
            elif opts:
                ans_map[q_num] = opts
        if ans_map or bonus:
            return dict(sorted(ans_map.items())), bonus

    # Fallback 1 kolom huruf
    if df.shape[1] == 1:
        ans_map = {}
        bonus = set()
        for idx, raw_val in enumerate(df.iloc[:, 0].dropna().tolist()[:MAX_QUESTIONS], start=1):
            opts, is_bonus = normalize_multi_answer_cell(str(raw_val))
            if is_bonus:
                bonus.add(idx)
            elif opts:
                ans_map[idx] = opts
        if ans_map or bonus:
            return ans_map, bonus

    raise ValueError(
        "Struktur file kunci tidak dikenali. Gunakan kolom 'No' dan 'Kunci' "
        "(atau unduh Template Excel yang tersedia)."
    )


def parse_answer_key_file_extended(
    file_bytes: bytes, filename: str
) -> tuple[dict[int, set[str]], set[int]]:
    """Muat kunci jawaban (mendukung multi-benar & BONUS) dari .xlsx, .csv, .txt, atau .json."""
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""

    if ext in {"xlsx", "xls"}:
        df = pd.read_excel(io.BytesIO(file_bytes))
        return _parse_dataframe_key_extended(df)

    if ext == "csv":
        text = file_bytes.decode("utf-8-sig", errors="replace")
        try:
            dialect = csv.Sniffer().sniff(text[:2048], delimiters=",;\t")
            sep = dialect.delimiter
        except csv.Error:
            sep = ";" if text.count(";") > text.count(",") else ","
        df = pd.read_csv(io.StringIO(text), sep=sep)
        return _parse_dataframe_key_extended(df)

    if ext == "json":
        data = json.loads(file_bytes.decode("utf-8-sig"))
        if isinstance(data, list):
            ans_map: dict[int, set[str]] = {}
            bonus: set[int] = set()
            for idx, v in enumerate(data[:MAX_QUESTIONS], start=1):
                opts, is_bonus = normalize_multi_answer_cell(str(v))
                if is_bonus:
                    bonus.add(idx)
                elif opts:
                    ans_map[idx] = opts
            return ans_map, bonus
        if isinstance(data, dict):
            target = data["jawaban"] if isinstance(data.get("jawaban"), dict) else data
            ans_map = {}
            bonus = set()
            for k, v in target.items():
                try:
                    q_num = int(str(k).strip())
                except ValueError:
                    continue
                if not (1 <= q_num <= MAX_QUESTIONS):
                    continue
                if isinstance(v, list):
                    opts = {str(x).strip().upper() for x in v} & VALID_OPTION_SET
                    if opts:
                        ans_map[q_num] = opts
                else:
                    opts, is_bonus = normalize_multi_answer_cell(str(v))
                    if is_bonus:
                        bonus.add(q_num)
                    elif opts:
                        ans_map[q_num] = opts
            if ans_map or bonus:
                return dict(sorted(ans_map.items())), bonus
        raise ValueError("Format JSON kunci harus berupa list ['A','B',...] atau objek {'1':'A',...}.")

    if ext == "txt":
        return parse_text_key_extended(file_bytes.decode("utf-8-sig", errors="replace"))

    raise ValueError(f"Ekstensi file kunci '.{ext}' belum didukung. Gunakan .xlsx, .csv, .txt, atau .json.")


def parse_answer_key_file(file_bytes: bytes, filename: str) -> dict[int, str]:
    """Wrapper kompatibel v1: kembalikan dict {nomor: 'A'..'E'}."""
    ans_map, _ = parse_answer_key_file_extended(file_bytes, filename)
    return {k: sorted(v)[0] for k, v in ans_map.items() if v}


def build_key_template_excel(num_questions: int = 40) -> bytes:
    """Buat file template Excel (.xlsx) siap isi untuk kunci jawaban."""
    n = max(1, min(MAX_QUESTIONS, int(num_questions)))
    df = pd.DataFrame({"No": list(range(1, n + 1)), "Kunci": [""] * n})
    guide = pd.DataFrame(
        {
            "Petunjuk Pengisian": [
                "Isi kolom Kunci dengan huruf A, B, C, D, atau E.",
                "Untuk soal dengan lebih dari satu jawaban benar, pisahkan dengan koma (misal: A,C).",
                "Untuk soal yang dianulir / bonus, ketik: BONUS.",
            ]
        }
    )
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Kunci_Jawaban")
        guide.to_excel(writer, index=False, sheet_name="Petunjuk")
    return buf.getvalue()


def export_keys_json(keys: list[AnswerKey]) -> bytes:
    """Ekspor daftar multi-kunci ke JSON agar bisa disimpan dan diimpor ulang."""
    payload = {
        "schema_version": 2,
        "keys": [k.to_json_dict() for k in keys],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")


def import_keys_json(file_bytes: bytes) -> list[AnswerKey]:
    """Impor daftar multi-kunci dari JSON hasil ekspor aplikasi."""
    data = json.loads(file_bytes.decode("utf-8-sig"))
    if isinstance(data, dict) and isinstance(data.get("keys"), list):
        return [AnswerKey.from_json_dict(item) for item in data["keys"] if isinstance(item, dict)]
    if isinstance(data, dict) and "answers" in data:
        return [AnswerKey.from_json_dict(data)]
    raise ValueError("File JSON bukan paket kunci jawaban yang valid dari aplikasi ini.")
