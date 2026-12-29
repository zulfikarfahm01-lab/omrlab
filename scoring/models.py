"""Model data untuk multi-kunci jawaban, konfigurasi skor, dan hasil koreksi."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

VALID_OPTIONS = ("A", "B", "C", "D", "E")
VALID_OPTION_SET = set(VALID_OPTIONS)
MAX_QUESTIONS = 120


@dataclass(frozen=True)
class ScoringConfig:
    """Pengaturan skema penilaian."""

    mode: str = "scale_100"  # "scale_100" atau "custom"
    correct_points: float = 1.0
    wrong_points: float = 0.0  # default 0 sesuai standar sekolah
    blank_points: float = 0.0


@dataclass
class AnswerKey:
    """Satu kunci jawaban lengkap dengan identitas (Mapel, Kelas, Paket) & aturan skor."""

    mapel: str
    kelas: str = ""
    paket: str = ""
    num_questions: int = 40
    # nomor (1..60) -> himpunan huruf benar (mendukung >1 jawaban benar, mis. {"A", "C"})
    answers: dict[int, set[str]] = field(default_factory=dict)
    bonus_questions: set[int] = field(default_factory=set)
    kkm: float = 75.0
    scoring: ScoringConfig = field(default_factory=ScoringConfig)
    source: str = ""
    key_id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])

    @property
    def label(self) -> str:
        parts = [self.mapel or "Tanpa Mapel"]
        if self.kelas:
            parts.append(f"Kelas {self.kelas}")
        if self.paket:
            parts.append(f"Paket {self.paket}")
        return " · ".join(parts)

    def single_answer_map(self) -> dict[int, str]:
        """Representasi ringkas nomor -> string kunci (mis. 'A' atau 'A,C' atau 'BONUS')."""
        out: dict[int, str] = {}
        for q_num in range(1, self.num_questions + 1):
            if q_num in self.bonus_questions:
                out[q_num] = "BONUS"
            elif q_num in self.answers and self.answers[q_num]:
                out[q_num] = ",".join(sorted(self.answers[q_num]))
        return out

    def active_question_numbers(self) -> list[int]:
        """Daftar nomor soal yang aktif dikoreksi."""
        nums = set(self.answers.keys()) | set(self.bonus_questions)
        return sorted(n for n in nums if 1 <= n <= MAX_QUESTIONS)

    def to_json_dict(self) -> dict:
        return {
            "key_id": self.key_id,
            "mapel": self.mapel,
            "kelas": self.kelas,
            "paket": self.paket,
            "num_questions": self.num_questions,
            "answers": {str(k): sorted(v) for k, v in sorted(self.answers.items())},
            "bonus_questions": sorted(self.bonus_questions),
            "kkm": self.kkm,
            "scoring": {
                "mode": self.scoring.mode,
                "correct_points": self.scoring.correct_points,
                "wrong_points": self.scoring.wrong_points,
                "blank_points": self.scoring.blank_points,
            },
            "source": self.source,
        }

    @classmethod
    def from_json_dict(cls, data: dict) -> "AnswerKey":
        raw_ans = data.get("answers", {})
        parsed_ans: dict[int, set[str]] = {}
        for k, v in raw_ans.items():
            try:
                q_num = int(str(k).strip())
            except ValueError:
                continue
            if not (1 <= q_num <= MAX_QUESTIONS):
                continue
            if isinstance(v, str):
                opts = {ch.strip().upper() for ch in v.replace("/", ",").split(",") if ch.strip()}
            elif isinstance(v, (list, set, tuple)):
                opts = {str(ch).strip().upper() for ch in v}
            else:
                opts = set()
            opts = opts & VALID_OPTION_SET
            if opts:
                parsed_ans[q_num] = opts

        bonus = {
            int(n)
            for n in data.get("bonus_questions", [])
            if 1 <= int(n) <= MAX_QUESTIONS
        }
        sc_raw = data.get("scoring") or {}
        scoring = ScoringConfig(
            mode=str(sc_raw.get("mode", "scale_100")),
            correct_points=float(sc_raw.get("correct_points", 1.0)),
            wrong_points=float(sc_raw.get("wrong_points", 0.0)),
            blank_points=float(sc_raw.get("blank_points", 0.0)),
        )
        max_q = max(
            [int(data.get("num_questions", 40))]
            + list(parsed_ans.keys())
            + list(bonus)
        )
        return cls(
            key_id=str(data.get("key_id") or uuid.uuid4().hex[:8]),
            mapel=str(data.get("mapel", "")).strip().upper(),
            kelas=str(data.get("kelas", "")).strip().upper(),
            paket=str(data.get("paket", "")).strip().upper(),
            num_questions=min(MAX_QUESTIONS, max(1, max_q)),
            answers=parsed_ans,
            bonus_questions=bonus,
            kkm=float(data.get("kkm", 75.0)),
            scoring=scoring,
            source=str(data.get("source", "")),
        )


@dataclass(frozen=True)
class GradeResult:
    """Hasil koreksi satu lembar LJK terhadap satu kunci jawaban."""

    total_soal: int
    benar: int
    salah: int
    kosong: int
    ganda: int
    nilai: float
    status_per_soal: list[str]  # panjang 60: "B", "S", "K", "G", "BONUS", atau ""
    bonus: int = 0
    kkm: float = 75.0
    tuntas: bool = False
    key_id: str = ""
    key_label: str = ""
