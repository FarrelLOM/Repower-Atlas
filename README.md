# REPOWER Atlas

Dashboard web untuk memantau dan menganalisis data energi Indonesia dalam konteks dunia, dengan alur kerja yang meniru asisten riset: ambil data publik, validasi, modelkan, lalu laporkan dengan jejak sumber. Proyek ini dirancang sebagai alat skrining awal konversi PLTU ke PLTN, mengikuti kerangka penilaian IAEA (INPRO, KIND, RTA) secara konseptual.

> **Catatan penting.** Ini proyek portofolio berbasis data publik. Hasil skrining PLTU dan pembanding opsi adalah **alat demonstrasi alur kerja, bukan studi kelayakan atau penilaian ahli**. Angka awal di halaman Opsi (skor dan asumsi biaya) adalah **placeholder** yang harus diganti dengan nilai bersumber.

## Fitur

| Halaman | Fungsi |
|---|---|
| **Beranda** | KPI energi Indonesia, sorotan anomali, gempa, dan jumlah PLTU |
| **Tren** | 11 indikator World Bank (1990 hingga terbaru) untuk 11 negara, proyeksi 3 tahun dengan interval, perbandingan lintas negara |
| **Peta** | Gempa 30 hari (USGS) dan PLTU (OpenStreetMap, Wikidata); skrining multikriteria dengan bobot yang dapat digeser, elevasi, risiko gempa, dan analisis stabilitas ranking |
| **Berita** | Berita terkait batu bara, nuklir, transisi energi, dan kelistrikan (NewsAPI dan GDELT), dengan ulasan AI yang angkanya diverifikasi |
| **Opsi** | Pembanding PLTU, PLTN, SMR, dan PLTS bergaya KIND/INPRO, kalkulator LCOE, sensitivitas WACC dan harga karbon |
| **AI** | Tanya jawab yang hanya memakai fakta dari database, dengan verifikasi angka dan kewajiban menolak menebak, plus evaluasi terukur |
| **Laporan** | Laporan otomatis terenkripsi dengan SHA-256, opsional dengan analisis Azure OpenAI |
| **Metodologi** | Kartu penjelasan kondisi data dan skor kualitas per indikator |
| **Data** | Pemantauan pengambilan data, kartu model, anomali, dan lampiran (Cloudinary) |

## Arsitektur

```
Sumber publik --> ingest (retry, mirror, hash SHA-256) --> MySQL
                                                              |
        Model peramalan + anomali (python -m app.ml) <--------+
                                                              |
FastAPI (auth JWT, CSP, rate limit) <-------------------------+--> Azure OpenAI (opsional, angka diverifikasi)
        |
        +--> halaman statis (HTML + JS + Chart.js + Leaflet + anime.js)
```

Prinsip desain: **angka dari kode, kata dari AI**. Semua statistik dihitung oleh kode dari data tervalidasi. AI hanya menyusun narasi, dan keluarannya ditolak otomatis bila memuat angka yang tidak ada di data.

## Sumber data

| Sumber | Dipakai untuk | Catatan |
|---|---|---|
| World Bank (WDI) | Indikator energi tahunan | Periksa lisensi dan ketentuan terbaru |
| USGS Earthquake Catalog | Gempa terkini dan riwayat M5+ | Data publik |
| OpenStreetMap (Overpass) | Lokasi dan atribut PLTU | ODbL, wajib atribusi; kelengkapan tag bervariasi |
| Wikidata | Pelengkap data PLTU | CC0 |
| Open-Meteo | Elevasi | Gratis untuk penggunaan non-komersial |
| NewsAPI | Berita mancanegara | Perlu kunci; paket gratis hanya untuk pengembangan dan artikel tertunda |
| GDELT | Berita lokal | Batas 1 permintaan per sekitar 5 detik |

Statistik resmi bersifat tahunan dan tertinggal; hanya gempa dan berita yang mendekati terkini. Selalu periksa ketentuan penggunaan tiap sumber sebelum memakai di luar demonstrasi.

## Memulai

Prasyarat: Python 3.10 atau lebih baru (diuji pada 3.12) dan MySQL 8.

```bash
git clone <url-repo> && cd repower-atlas
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-local.txt
cp .env.example .env                                   # Windows: copy .env.example .env
mysql -u root -p < schema.sql                          # opsional; aplikasi juga membuat tabel otomatis
python -m app.check                                    # uji semua kredensial dan layanan
python -m app.run                                      # buka http://127.0.0.1:8000
```

Setelah masuk dengan akun admin dari `.env`: buka halaman **Data**, klik **Perbarui data**, tunggu sampai log terisi (peta PLTU bisa makan beberapa menit), lalu latih model dengan `python -m app.ml`.

## Konfigurasi (`.env`)

| Variabel | Wajib | Keterangan |
|---|---|---|
| `APP_ENV`, `APP_HOST`, `APP_PORT` | tidak | Mode (`production` mengaktifkan HSTS dan cookie aman), host, dan port |
| `INGEST_INTERVAL_MIN` | tidak | Interval pengambilan data otomatis (menit) |
| `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` | ya | Koneksi MySQL |
| `JWT_SECRET` | ya | Minimal 32 karakter (`openssl rand -hex 32`) |
| `FERNET_KEY` | ya | Kunci enkripsi laporan (lihat komentar di `.env.example`) |
| `ADMIN_USER`, `ADMIN_PASSWORD` | ya | Akun admin; mengubah sandi di `.env` otomatis tersinkron saat restart |
| `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET`, `CLOUDINARY_FOLDER` | ya | Penyimpanan lampiran |
| `MAX_UPLOAD_MB` | tidak | Batas ukuran unggahan |
| `APP_CONTACT` | disarankan | Email atau situs Anda; dikirim di User-Agent karena Overpass dan Wikidata meminta kontak |
| `NEWSAPI_KEY` | tidak | Mengaktifkan berita mancanegara |
| `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_KEY`, `AZURE_OPENAI_DEPLOYMENT`, `AZURE_OPENAI_API_VERSION` | tidak | Mengaktifkan fitur AI. Endpoint hanya host (`https://NAMA.openai.azure.com`), deployment adalah nama deployment, bukan nama model |
| `AZURE_PRICE_IN_PER_M`, `AZURE_PRICE_OUT_PER_M` | tidak | Harga per 1 juta token untuk estimasi biaya |

Jangan pernah meng-commit file `.env`.

## Perintah

| Perintah | Fungsi |
|---|---|
| `python -m app.run` | Menjalankan aplikasi |
| `python -m app.refresh --ml` | Pekerjaan berat dari laptop (peta PLTU, berita, pelatihan model) ke database di `.env` |
| `python -m app.check` | Menguji `.env`, MySQL, Cloudinary, Azure OpenAI, NewsAPI, dan layanan data |
| `python -m app.ml` | Melatih model (naif, drift, tren, MLP global) dengan backtest, dan mendeteksi anomali |
| `python -m app.evalai` | Evaluasi AI: 24 pertanyaan, mengukur verifikasi angka, akurasi menjawab, akurasi menolak, latensi, token |
| `python -m app.reportpack --refresh --train` | Menyusun laporan PDF analisis di komputer lokal dan mengunggahnya ke Lampiran |
| `pytest` | Uji otomatis |

## Struktur proyek

```
app/        main.py (API), ingest.py, news.py, ml.py, ai.py, facts.py, evalai.py,
            quality.py, media.py, config.py, db.py, check.py, run.py, reportpack.py
public/     halaman HTML, ui.js, style.css (dilayani CDN di Vercel)
main.py     titik masuk Vercel (mengekspos objek app)
vercel.json cron harian pengambilan data
tests/      uji pytest
eval/       hasil evaluasi AI terakhir
laporan/    PDF yang dihasilkan reportpack
schema.sql  struktur database
```

## Deploy ke Vercel

`main.py` mengekspos objek `app` untuk runtime Python Vercel, dan halaman statis ada di `public/`.

1. Siapkan database MySQL eksternal, lalu jalankan `schema.sql` (tabel juga dibuat otomatis saat pertama jalan).
2. Impor repo di Vercel dan isi semua variabel dari `.env.example` di Settings, Environment Variables. Tambahkan `CRON_SECRET` (string acak) dan `APP_ENV=production`; isi `DB_SSL=true` jika penyedia MySQL mewajibkan TLS.
3. Deploy, lalu buka `https://NAMA-PROYEK.vercel.app/api/health`; hasilnya harus `"db": "ok"`.
4. Isi data berat dari laptop ke database yang sama: `python -m app.refresh --ml`.

Batas di Vercel: tidak ada thread latar (data diambil oleh Vercel Cron harian dan tombol Perbarui data, tanpa peta PLTU); peta PLTU, pelatihan model, dan laporan PDF dijalankan dari laptop; unggahan maksimal 4 MB; paket gratis hanya untuk penggunaan non-komersial; cache dan pembatas laju bersifat per instans.

## Keamanan

Kata sandi di-hash Argon2; sesi JWT di cookie httpOnly SameSite=Strict; laporan disimpan terenkripsi (Fernet) beserta SHA-256 untuk cek integritas; query berparameter; Content-Security-Policy dan header keamanan; pembatasan percobaan login dan permintaan AI; header anti-CSRF; validasi unggahan lewat tipe dan byte awal berkas; semua rahasia di `.env`. Untuk produksi, jalankan di belakang HTTPS dan set `APP_ENV=production`.

## Keterbatasan

- Data World Bank tahunan dan tertinggal; korelasi bukan kausalitas.
- Data PLTU dari OpenStreetMap dan Wikidata tidak lengkap; nilai kosong dinilai netral dalam skrining.
- Model peramalan sederhana dengan data tahunan (sekitar 30 titik per deret); hasilnya dibandingkan dengan baseline dan tidak boleh dibaca sebagai prediksi pasti.
- Ulasan AI atas berita hanya membaca judul dan ringkasan, bukan teks penuh.
- Skor INPRO dan asumsi LCOE awal adalah placeholder.

## Pengembangan lanjutan

Impor Global Coal Plant Tracker untuk kelengkapan PLTU, backtest multi-origin dan interval konformal, radar berita dengan klasifikasi NLP, mode snapshot data tanpa internet, dan RAG atas dokumen terbuka.

## Lisensi dan atribusi

Tentukan lisensi sebelum dipublikasikan. Data dan peta berasal dari pihak ketiga dengan ketentuan masing-masing; atribusi OpenStreetMap dan CARTO ditampilkan di peta.

Dibangun dengan bantuan asisten AI (Claude); seluruh kode ditinjau dan diuji oleh pemilik proyek.
