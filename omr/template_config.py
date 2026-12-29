"""Konfigurasi multi-template LJK OMR (MAI Amanatul Ummah 60 Soal & 120 Soal)."""

from __future__ import annotations

from dataclasses import dataclass

CANON_W = 2040
CANON_H = 2780

# Radius sampling bagian dalam gelembung (menghindari garis tepi lingkaran r ~ 19.5 px)
BUBBLE_INNER_RADIUS = 13.0
BUBBLE_OUTER_RADIUS = 19.5

# Threshold deteksi standar (skala 0.0 - 1.0, disesuaikan dengan preset sensitivitas)
LETTER_ABS_THRESHOLD = 0.43
LETTER_CONTRAST_MIN = 0.12
LETTER_BORDERLINE_THRESHOLD = 0.38

DOT_ABS_THRESHOLD = 0.32
DOT_CONTRAST_MIN = 0.18
DOT_BORDERLINE_THRESHOLD = 0.22


@dataclass(frozen=True)
class GridSpec:
    xs: tuple[float, ...]
    ys: tuple[float, ...]


@dataclass(frozen=True)
class LJKTemplate:
    """Definisi lengkap satu format kertas LJK OMR pada kanvas kanonik 2040x2780."""

    template_id: str
    name: str
    short_name: str
    total_questions: int
    questions_per_col: int
    num_answer_cols: int
    nama_chars: str
    nama_grid: GridSpec
    nopes_digits: str
    nopes_grid: GridSpec
    kelas_labels: tuple[str, ...]
    kelas_grid: GridSpec
    mapel_columns: tuple[tuple[str, ...], ...]
    mapel_grid: GridSpec
    answer_options: tuple[str, ...]
    jawaban_grid: GridSpec
    # Kotak crop (y0, y1, x0, x1) untuk antrean verifikasi
    crop_boxes: dict[str, tuple[int, int, int, int]]
    canon_w: int = CANON_W
    canon_h: int = CANON_H
    bubble_inner_radius: float = BUBBLE_INNER_RADIUS
    bubble_outer_radius: float = BUBBLE_OUTER_RADIUS
    letter_abs_threshold: float = LETTER_ABS_THRESHOLD
    letter_contrast_min: float = LETTER_CONTRAST_MIN
    letter_borderline_threshold: float = LETTER_BORDERLINE_THRESHOLD
    nama_abs_threshold: float | None = None
    nama_contrast_min: float | None = None
    nama_borderline_threshold: float | None = None
    dot_abs_threshold: float = DOT_ABS_THRESHOLD
    dot_contrast_min: float = DOT_CONTRAST_MIN
    dot_borderline_threshold: float = DOT_BORDERLINE_THRESHOLD

    @property
    def all_mapel_labels(self) -> tuple[str, ...]:
        return tuple(label for col in self.mapel_columns for label in col)


# ==============================================================================
# TEMPLATE 1: MAI AMANATUL UMMAH — 60 SOAL
# ==============================================================================
NAMA_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ "
NAMA_GRID = GridSpec(
    xs=(
        55.5, 105.2, 152.5, 202.0, 250.5, 299.5, 347.0, 396.5, 443.8, 493.2,
        540.5, 589.5, 638.0, 687.2, 734.5, 783.8, 830.0, 879.2, 927.0, 975.8,
    ),
    ys=(
        846.6, 894.9, 943.0, 991.5, 1039.5, 1088.0, 1136.4, 1184.5, 1232.8,
        1281.1, 1329.5, 1377.8, 1426.0, 1474.0, 1522.2, 1570.5, 1618.8, 1666.9,
        1715.5, 1763.5, 1812.0, 1860.2, 1908.5, 1956.5, 2004.6, 2053.0, 2100.8,
    ),
)

NOPES_DIGITS = "0123456789"
NOPES_GRID = GridSpec(
    xs=(54.8, 108.0, 161.8, 215.9, 269.4, 323.0, 376.8, 430.2, 484.0, 537.8),
    ys=(2292.9, 2341.5, 2389.8, 2438.2, 2486.9, 2535.2, 2583.8, 2632.5, 2680.8, 2728.6),
)

KELAS_LABELS = ("X", "XI", "XII", "ULA", "TSANI", "TSALIS")
KELAS_GRID = GridSpec(
    xs=(1067.4,),
    ys=(2039.2, 2088.5, 2137.0, 2185.2, 2234.8, 2284.5),
)

MAPEL_COLUMNS: tuple[tuple[str, ...], ...] = (
    (
        "MATEMATIKA",
        "KIMIA",
        "FISIKA",
        "BIOLOGI",
        "BHS. INDONESIA",
        "BHS. INGGRIS",
        "HADIST",
        "NAHWU",
        "SHOROF",
        "LAINNYA",
    ),
    (
        "SEJARAH",
        "PKN",
        "SOSIOLOGI",
        "GEOGRAFI",
        "EKONOMI",
        "SENI BUDAYA",
        "TAUHID",
        "USUL FIQH",
        "TAFSIR",
    ),
    (
        "FIQIH MUADALAH",
        "SKI",
        "QUR'AN - HADIST",
        "AQIDAH",
        "BHS. ARAB",
        "FIQIH UAMBN",
        "TARIKH",
        "AKHLAQ",
        "TAJWID",
    ),
)
ALL_MAPEL_LABELS: tuple[str, ...] = tuple(
    label for col in MAPEL_COLUMNS for label in col
)
MAPEL_GRID = GridSpec(
    xs=(1093.1, 1406.5, 1721.0),
    ys=(1299.8, 1366.5, 1433.5, 1500.8, 1567.5, 1634.5, 1701.8, 1768.8, 1836.5, 1902.5),
)

ANSWER_OPTIONS = ("A", "B", "C", "D", "E")
JAWABAN_GRID = GridSpec(
    xs=(
        1117.5, 1166.5, 1215.0, 1263.5, 1312.5,
        1446.5, 1495.5, 1544.4, 1592.8, 1641.5,
        1790.5, 1839.2, 1888.1, 1937.2, 1985.8,
    ),
    ys=(
        116.0, 171.5, 227.0, 282.0, 337.5,
        393.0, 448.2, 503.0, 558.5, 613.5,
        668.0, 722.5, 777.2, 832.0, 886.5,
        941.5, 996.2, 1050.8, 1105.5, 1160.0,
    ),
)

TEMPLATE_MAI_60 = LJKTemplate(
    template_id="mai_60",
    name="MAI Amanatul Ummah — 60 Soal",
    short_name="60 Soal",
    total_questions=60,
    questions_per_col=20,
    num_answer_cols=3,
    nama_chars=NAMA_CHARS,
    nama_grid=NAMA_GRID,
    nopes_digits=NOPES_DIGITS,
    nopes_grid=NOPES_GRID,
    kelas_labels=KELAS_LABELS,
    kelas_grid=KELAS_GRID,
    mapel_columns=MAPEL_COLUMNS,
    mapel_grid=MAPEL_GRID,
    answer_options=ANSWER_OPTIONS,
    jawaban_grid=JAWABAN_GRID,
    crop_boxes={
        "nama": (710, 980, 20, 1010),
        "nopes": (2140, 2760, 20, 580),
        "kelas": (1960, 2320, 1025, 1255),
        "mapel": (1210, 1960, 1025, 2015),
    },
)

# ==============================================================================
# TEMPLATE 2: MAI AMANATUL UMMAH — 120 SOAL (Try Out / Ujian 120 Soal)
# ==============================================================================
TEMPLATE_MAI_120 = LJKTemplate(
    template_id="mai_120",
    name="MAI Amanatul Ummah — 120 Soal",
    short_name="120 Soal",
    total_questions=120,
    questions_per_col=40,
    num_answer_cols=3,
    nama_chars="ABCDEFGHIJKLMNOPQRSTUVWXYZ",
    nama_grid=GridSpec(
        xs=(
            53.5, 101.5, 149.5, 197.0, 245.0, 293.0, 341.0, 389.0, 436.5, 484.5,
            532.5, 580.2, 628.0, 676.0, 724.0, 772.0, 819.5, 867.5, 915.5, 963.5,
        ),
        ys=(
            1015.0, 1059.5, 1103.5, 1148.0, 1192.2, 1236.8, 1281.2, 1325.8,
            1369.8, 1414.2, 1458.0, 1502.0, 1545.8, 1590.0, 1634.5, 1678.5,
            1722.5, 1767.0, 1811.0, 1855.5, 1899.0, 1943.5, 1987.5, 2031.5,
            2077.0, 2122.2,
        ),
    ),
    nopes_digits="0123456789",
    nopes_grid=GridSpec(
        xs=(54.5, 102.5, 150.8, 198.5, 246.5, 294.2, 342.0, 390.0, 437.8, 485.5),
        ys=(2322.0, 2366.8, 2410.8, 2455.0, 2499.5, 2544.0, 2588.8, 2633.2, 2677.2, 2720.5),
    ),
    kelas_labels=("X", "XI", "XII"),
    kelas_grid=GridSpec(
        xs=(1564.5,),
        ys=(2371.5, 2418.0, 2464.0),
    ),
    mapel_columns=(
        (
            "BHS. INDONESIA",
            "BHS. INGGRIS",
            "MATEMATIKA",
            "FISIKA",
            "KIMIA",
            "BIOLOGI",
        ),
        (
            "IPS",
            "AGAMA",
            "LAINNYA",
        ),
    ),
    mapel_grid=GridSpec(
        xs=(1064.5, 1340.5),
        ys=(2388.2, 2434.5, 2481.2, 2528.0, 2574.5, 2621.5),
    ),
    answer_options=("A", "B", "C", "D", "E"),
    jawaban_grid=GridSpec(
        xs=(
            # Soal 1-40 (A-E)
            1108.8, 1158.5, 1207.5, 1257.0, 1306.5,
            # Soal 41-80 (A-E)
            1446.5, 1496.0, 1545.5, 1595.0, 1644.5,
            # Soal 81-120 (A-E)
            1779.5, 1828.5, 1878.0, 1927.5, 1977.0,
        ),
        ys=(
            163.5, 216.5, 269.5, 322.5, 375.5, 428.5, 481.5, 534.5,
            586.5, 639.5, 692.0, 744.5, 798.0, 851.0, 903.5, 956.5,
            1009.0, 1061.5, 1114.0, 1166.5, 1219.5, 1272.0, 1324.5, 1378.0,
            1430.5, 1483.0, 1535.2, 1587.0, 1640.5, 1693.0, 1745.5, 1798.0,
            1850.0, 1902.5, 1955.5, 2007.5, 2059.5, 2112.5, 2164.0, 2215.5,
        ),
    ),
    crop_boxes={
        "nama": (880, 1060, 20, 1000),
        "nopes": (2180, 2755, 20, 525),
        "kelas": (2280, 2505, 1530, 1755),
        "mapel": (2280, 2755, 1020, 1525),
    },
    # Font huruf cetak M/W pada grid NAMA 120 soal lebih tebal (~0.45), sehingga ambang NAMA dinaikkan khusus
    nama_abs_threshold=0.50,
    nama_contrast_min=0.17,
    nama_borderline_threshold=0.47,
)

DEFAULT_TEMPLATE_ID = "mai_60"

TEMPLATES: dict[str, LJKTemplate] = {
    TEMPLATE_MAI_60.template_id: TEMPLATE_MAI_60,
    TEMPLATE_MAI_120.template_id: TEMPLATE_MAI_120,
}


def get_template(template_id: str | None = None) -> LJKTemplate:
    """Ambil objek LJKTemplate berdasarkan ID (default: mai_60)."""
    key = (template_id or DEFAULT_TEMPLATE_ID).strip()
    if key not in TEMPLATES:
        raise ValueError(f"Template LJK '{key}' tidak dikenali.")
    return TEMPLATES[key]
