# 🌲 Pantau Hutan: KPH Guard Priority Alert System

**Pantau Hutan** adalah sistem informasi geografis berbasis web yang dirancang khusus untuk Kesatuan Pengelolaan Hutan (KPH) guna memprioritaskan penanganan alert deforestasi (seperti dari Global Forest Watch/GLAD). Sistem ini secara otomatis menganalisis, memperkaya, dan mengklasifikasikan titik alert berdasarkan status legalitas, aksesibilitas lapangan, dan konsentrasi kerusakan, membantu tim patroli dalam merencanakan operasi lapangan yang efektif.

---

## 🎯 Metodologi Prioritisasi

Sistem ini menggunakan pendekatan grid spasial (5x5 km) untuk menilai tingkat urgensi penanganan deforestasi berdasarkan dua mode analisis utama:

1. **Pantau Jejak (Fokus Penegakan Hukum)**
   * Memprioritaskan area dengan **luasan deforestasi ilegal terbesar**.
   * Titik alert dianggap ilegal jika berada di dalam *Kawasan Hutan* tetapi di luar batas *Izin Konsesi* yang sah.
   * Sangat efektif untuk membantu tim patroli menargetkan titik perambahan dan *illegal logging* berskala masif.

2. **Lanskap (Fokus Konservasi Ekosistem)**
   * Memprioritaskan area menggunakan perhitungan komprehensif **Skor Kepedulian (Concern Score)**.
   * Parameter yang dinilai meliputi:
     * **Fungsi Kawasan**: Hutan Lindung dan Konservasi mendapat bobot lebih tinggi.
     * **Tutupan Lahan**: Area dengan tutupan Hutan Alam yang terancam.
     * **Aksesibilitas**: Jarak dari jalan utama (jarak dekat lebih rentan perambahan lanjutan).
     * **Topografi**: Kemiringan lereng (kelerengan curam lebih berisiko bencana ekologis jika gundul).
   * Ditujukan untuk perencanaan mitigasi strategis, pemulihan ekosistem, dan patroli perlindungan nilai konservasi tinggi.

---

## ✨ Fitur Utama

### 1. Geospatial Analysis Engine (Backend)
*   **Spatial Enrichment**: Memperkaya data alert mentah (CSV) dengan informasi spasial secara real-time.
    *   **Kawasan Hutan**: Memastikan alert berada di dalam wilayah kerja KPH.
    *   **Izin Konsesi**: Mengklasifikasikan status legalitas alert (Legal vs. Ilegal).
    *   **Jaringan Jalan**: Menghitung jarak terdekat ke akses jalan (*dist_road_m*) untuk estimasi aksesibilitas patroli.
    *   **DEM SRTM**: Mengekstraksi data elevasi dan menghitung kelerengan (*slope*) menggunakan algoritma Horn's 3x3 window untuk gambaran kondisi medan.
*   **Grid Prioritization**: Mengelompokkan titik alert ke dalam grid analisis berukuran 5x5 km dan memberikan skor prioritas (Critical, High, Medium, Low) berdasarkan mode analisis:
    *   **Pantau Jejak**: Fokus pada deteksi luasan aktivitas ilegal.
    *   **Lanskap**: Fokus pada fungsi kawasan dan tutupan hutan yang lebih luas.
*   **Time Filtering**: Memfilter data alert berdasarkan rentang waktu terbaru (1, 3, atau 6 bulan).

### 2. Interactive Dashboard (Frontend)
*   **Dynamic Map HUD**: Antarmuka bergaya *glassmorphism* modern untuk mengontrol visibilitas peta.
*   **Smart Marker Clustering**: Pengelompokan titik alert secara dinamis untuk performa render yang tinggi.
*   **High-Accessibility Pulse**: Titik alert yang berada kurang dari 500 meter dari jalan utama akan menampilkan animasi *pulse* (berdenyut) untuk menyoroti target patroli termudah.
*   **Reference Layers Toggle**: Fitur *lazy loading* untuk mengaktifkan/menonaktifkan layer referensi GeoJSON (Kawasan, Konsesi, Jalan) langsung dari menu Settings.
*   **Basemap Switcher**: Beralih mulus antara peta gelap (CartoDB Dark Matter) dan citra satelit (Esri World Imagery).

---

## 🛠️ Stack Teknologi

**Backend (API & Spatial Processing)**
*   **Python 3.10+**
*   **FastAPI**: Web framework asinkron untuk API.
*   **GeoPandas & Shapely**: Pemrosesan dan overlay vektor geospasial.
*   **Rasterio & Numpy**: Ekstraksi dan kalkulasi data raster (DEM/SRTM).
*   **Uvicorn**: ASGI Server.

**Frontend (UI & Mapping)**
*   **Svelte 5 & Vite**: Framework reaktif dan build tool super cepat.
*   **Leaflet.js**: Rendering peta interaktif.
*   **Lucide-Svelte**: Library ikonografi.
*   **Vanilla CSS**: Styling kustom berkinerja tinggi tanpa dependensi tambahan.

---

## 📂 Struktur Direktori

```text
C:\Prioritisasi_Alert\
├── backend/
│   ├── data/                 # Berisi file spatial (GPKG) & raster (TIF)
│   ├── utils/
│   │   └── spatial.py        # Mesin utama algoritma overlay & pengayaan
│   └── main.py               # Endpoint FastAPI & logic antrean proses
│
├── frontend/
│   ├── src/
│   │   ├── App.svelte        # Komponen utama UI Dashboard
│   │   └── main.ts           # Entry point Svelte
│   ├── public/               # Static assets
│   └── index.html            # Template HTML utama
└── README.md
```

---

## 🚀 Cara Menjalankan Aplikasi Lokal

### 1. Menjalankan Backend
1. Buka terminal baru dan arahkan ke folder `backend`:
   ```bash
   cd backend
   ```
2. Install requirements (jika belum):
   ```bash
   pip install -r requirements.txt
   ```
3. Pastikan file referensi berikut ada di dalam folder `backend/data/`:
   * `kawasan_hutan_kph.gpkg`
   * `izin_konsesi.gpkg`
   * `jaringan_jalan.gpkg`
   * `srtm_elevasi.tif`
4. Jalankan server FastAPI:
   ```bash
   python main.py
   ```
   *Backend akan berjalan di `http://localhost:8000`*

### 2. Menjalankan Frontend
1. Buka terminal baru dan arahkan ke folder `frontend`:
   ```bash
   cd frontend
   ```
2. Install dependensi (jika belum):
   ```bash
   npm install
   ```
3. Jalankan development server:
   ```bash
   npm run dev
   ```
   *Frontend akan berjalan di port yang diberikan Vite (biasanya `http://localhost:5173`)*

---

## 📌 Catatan untuk Developer
*   **Data Limit**: File DEM/SRTM dan `.gpkg` harus disesuaikan dengan wilayah studi KPH (Region of Interest) agar ukuran file tidak terlalu membebani memori saat `gpd.read_file()`.
*   **CORS**: Middleware CORS telah diaktifkan di FastAPI untuk menerima permintaan dari `localhost` (Frontend).

## 📄 Lisensi
Sistem ini dikembangkan khusus untuk mendukung operasi pelindungan hutan tingkat KPH.
