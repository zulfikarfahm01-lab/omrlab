"""Konfigurasi koordinat kanonik & label LJK OMR (MAI Amanatul Ummah)."""

from dataclasses import dataclass

CANON_W = 2040
CANON_H = 2780

# Radius sampling bagian dalam gelembung (menghindari garis tepi lingkaran r ~ 19.5 px)
BUBBLE_INNER_RADIUS = 13.0
BUBBLE_OUTER_RADIUS = 19.5

# Threshold deteksi standar (skala 0.0 - 1.0, disesuaikan dengan slider sensitivitas)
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


# 1. NAMA PESERTA: 20 kolom x 27 baris (A-Z + baris spasi/titik)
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

# 2. NOMOR PESERTA: 10 kolom x 10 baris (0-9)
NOPES_DIGITS = "0123456789"
NOPES_GRID = GridSpec(
    xs=(54.8, 108.0, 161.8, 215.9, 269.4, 323.0, 376.8, 430.2, 484.0, 537.8),
    ys=(2292.9, 2341.5, 2389.8, 2438.2, 2486.9, 2535.2, 2583.8, 2632.5, 2680.8, 2728.6),
)

# 3. KELAS: 1 kolom x 6 baris
KELAS_LABELS = ("X", "XI", "XII", "ULA", "TSANI", "TSALIS")
KELAS_GRID = GridSpec(
    xs=(1067.4,),
    ys=(2039.2, 2088.5, 2137.0, 2185.2, 2234.8, 2284.5),
)

# 4. MATA UJIAN (MAPEL): 3 kolom (10 + 9 + 9 = 28 mapel)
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
MAPEL_GRID = GridSpec(
    xs=(1093.1, 1406.5, 1721.0),
    ys=(1299.8, 1366.5, 1433.5, 1500.8, 1567.5, 1634.5, 1701.8, 1768.8, 1836.5, 1902.5),
)

# 5. JAWABAN: 60 soal (3 kolom x 20 baris x 5 pilihan A-E)
ANSWER_OPTIONS = ("A", "B", "C", "D", "E")
JAWABAN_GRID = GridSpec(
    xs=(
        # Soal 1-20 (A-E)
        1117.5, 1166.5, 1215.0, 1263.5, 1312.5,
        # Soal 21-40 (A-E)
        1446.5, 1495.5, 1544.4, 1592.8, 1641.5,
        # Soal 41-60 (A-E)
        1790.5, 1839.2, 1888.1, 1937.2, 1985.8,
    ),
    ys=(
        116.0, 171.5, 227.0, 282.0, 337.5,
        393.0, 448.2, 503.0, 558.5, 613.5,
        668.0, 722.5, 777.2, 832.0, 886.5,
        941.5, 996.2, 1050.8, 1105.5, 1160.0,
    ),
)
