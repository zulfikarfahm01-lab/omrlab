# OMR Scanner LJK (Mobile-First · Python + Streamlit)

Aplikasi web berbasis **Python (OpenCV + Pillow + Streamlit)** untuk membaca dan menilai Lembar Jawaban Komputer (LJK) format **MAI Amanatul Ummah** (**60 Soal** & **120 Soal**) langsung dari **HP**, **file scan scanner**, atau **Google Drive privat panitia**.

## Fitur Utama
- **Alur 3 Langkah Sederhana (Ramah HP 360–430 px):**
  1. **1. Kunci:** Simpan banyak kunci jawaban lengkap dengan identitas (**Mapel**, **Kelas**, **Paket**, **Jumlah Soal 1–60**, **KKM**), mendukung **4 cara input** (ketuk grid A–E ramah jari, tempel teks, upload Excel/CSV, atau foto LJK kunci), **soal bonus (dianulir)**, **lebih dari 1 jawaban benar**, **pengurang salah (default 0)**, serta **ekspor/impor paket kunci JSON**.
  2. **2. Scan:** Jalur utama **Foto HP** (kamera bawaan/galeri + jalur cepat kamera 1080p) dengan **cek kualitas otomatis** (buram, gelap, silau, sudut terpotong, resolusi kurang) dan **praproses anti-bayangan**, **Upload File** (flatbed `.tif`/`.png`/`.jpg`), dan **Google Drive privat** via Service Account (`st.secrets`), dilengkapi **mode beruntun** & **deteksi duplikat (No. Peserta + Mapel)**.
  3. **3. Hasil:** Ringkasan KPI (termasuk **% Tuntas ≥ KKM**), pencocokan kunci otomatis tanpa penilaian diam-diam, **antrean "Perlu dicek"** dengan **potongan gambar (crop)** & koreksi 1 ketuk, **Analisis Butir Soal** (`% Benar` & sebaran pilihan A–E), serta **Unduh Excel 3 sheet (`Nilai`, `Jawaban`, `Analisis Butir`)**.
- **Keamanan & Privasi:**
  - Gerbang **Kode Akses Panitia** via `st.secrets`.
  - Folder Google Drive privat menggunakan **Service Account** di `st.secrets` (tidak ada link folder atau kredensial di kode sumber).
  - Foto diproses di memori dan terisolasi per sesi pengguna.

## Konfigurasi `st.secrets` (Streamlit Cloud / Lokal)
Salin `.streamlit/secrets.toml.example` menjadi `.streamlit/secrets.toml` (jangan pernah di-commit ke Git) atau tempel ke **Settings → Secrets** di Streamlit Community Cloud:
- `[auth].access_code` — kode akses panitia.
- `[drive].folder_id` — ID folder Google Drive privat.
- `[gcp_service_account]` — kredensial JSON Service Account (bagikan folder Drive ke `client_email` sebagai Pelihat).

## Menjalankan Secara Lokal
```powershell
cd ljk-omr-scanner
.venv\Scripts\streamlit.exe run app.py
```

## Struktur Proyek
```text
ljk-omr-scanner/
├── app.py                   # Entry point tipis (kode akses + router 3 langkah)
├── omr/                     # Mesin OMR, praproses foto HP, cek kualitas, & crop verifikasi
├── scoring/                 # Multi-kunci, parser/JSON I/O, koreksi, analisis butir, Excel 3 sheet
├── integrations/            # Kode akses panitia & Google Drive privat (Service Account)
├── ui/                      # Antarmuka mobile-first (stepper, kunci, scan, hasil, kalibrasi)
├── tests/                   # Tes regresi flatbed, scoring, phone pipeline, auth & Drive
└── .streamlit/              # config.toml & secrets.toml.example
```
