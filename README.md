# OMR Scanner LJK (Streamlit + Python)

Aplikasi web berbasis **Python (OpenCV + Pillow + Streamlit)** untuk membaca Lembar Jawaban Komputer (LJK) format OMR **MAI Amanatul Ummah** langsung dari folder Google Drive publik atau upload manual, lengkap dengan **Upload Kunci Jawaban & Koreksi Otomatis**.

## Data yang Diekstrak & Fitur
- **Nama Peserta** (20 kolom A–Z + spasi)
- **Nomor Peserta / Nopes** (10 digit)
- **Kelas** (`X`, `XI`, `XII`, `ULA`, `TSANI`, `TSALIS`)
- **Mapel / Mata Ujian** (28 pilihan mata ujian)
- **Jawaban** (Soal 1–60 pilihan `A`–`E`, otomatis mendeteksi jawaban kosong & ganda)
- **Upload Kunci Jawaban & Koreksi Otomatis**:
  - Mendukung upload file `.xlsx`, `.csv`, `.txt`, `.json`, download **Template Excel Kunci**, scan 1 gambar **LJK Kunci Master**, atau tempel teks kunci manual + editor interaktif.
  - Pilihan skema penilaian: **Skala 0–100 (Otomatis)** atau **Skor Custom** (`+Benar / -Salah / Kosong`).
  - Rekap otomatis **Benar**, **Salah**, **Kosong**, **Nilai**, **Analisis Butir Soal (% Benar)**, serta tanda koreksi (`✅`/`❌`/`⬜`) di panel **Verifikasi Visual LJK**.
  - Ekspor hasil ke **Excel (`.xlsx` dengan sheet `Hasil_Koreksi` & `Analisis_Soal`)**, **CSV (`.csv`)**, dan **JSON (`.json`)**.

## Alur Kerja Google Drive
1. Upload hasil scan LJK (`.tif`, `.tiff`, `.png`, `.jpg`) ke folder Google Drive yang aksesnya diset **"Anyone with the link" (Pelihat)**.
2. Tempel URL folder Google Drive ke aplikasi web, lalu klik **Scan Folder / Cek File Baru** (atau aktifkan toggle **Auto-Cek File Baru**).
3. *(Opsional)* Buka tab **Kunci Jawaban & Koreksi** untuk mengunggah kunci jawaban — tabel hasil, statistik nilai, dan file ekspor langsung ter-update otomatis.

## Menjalankan Secara Lokal
```bash
git clone <URL_REPO_ANDA>
cd ljk-omr-scanner
python -m venv .venv
# Windows:
.venv\Scripts\activate
# Linux / macOS:
# source .venv/bin/activate

pip install -r requirements.txt
streamlit run app.py
```

## Deploy Gratis ke Streamlit Community Cloud dari GitHub
1. Push folder proyek ini ke repository GitHub Anda.
2. Buka [share.streamlit.io](https://share.streamlit.io/) dan login dengan akun GitHub.
3. Klik **New app**, pilih repository & branch Anda, lalu isi **Main file path** dengan `app.py`.
4. Klik **Deploy!** — aplikasi langsung aktif dan bisa membaca folder Google Drive publik tanpa perlu konfigurasi API Key / OAuth.

## Struktur Proyek
```text
ljk-omr-scanner/
├── app.py                  # Antarmuka web Streamlit (Drive, Upload, Kunci Jawaban & Koreksi)
├── omr_engine.py           # Deteksi bingkai, perspective warp, & pembacaan gelembung OMR
├── grading.py              # Parser kunci jawaban (Excel/CSV/TXT/JSON) & engine koreksi nilai
├── template_config.py      # Koordinat kanonik & tabel label LJK
├── gdrive_loader.py        # Pembaca folder & pengunduh file Google Drive publik
├── requirements.txt        # Dependensi Python (headless OpenCV untuk cloud deploy)
├── .streamlit/config.toml  # Konfigurasi tema & batas upload Streamlit
├── tests/
│   ├── verify_samples.py   # Skrip uji batch akurasi OMR
│   └── test_grading.py     # Unit test parser kunci jawaban & koreksi nilai
└── README.md
```
