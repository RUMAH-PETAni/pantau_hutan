# Dokumen Perencanaan Teknis: Pantau Hutan
## Sistem Prioritisasi Alert Deforestasi (Offline-First)

> **Versi:** 1.1 | **Status:** In Development | **Terakhir Diperbarui:** Mei 2026

---

## Daftar Isi

1. [Ringkasan Proyek](#1-ringkasan-proyek)
2. [Arsitektur Sistem](#2-arsitektur-sistem)
3. [Struktur Folder Proyek](#3-struktur-folder-proyek)
4. [Standar Data Referensi (GPKG & SRTM)](#4-standar-data-referensi)
5. [Skema Input CSV GFW](#5-skema-input-csv-gfw)
6. [Alur Kerja Backend (spatial.py)](#6-alur-kerja-backend)
7. [Algoritma Prioritisasi](#7-algoritma-prioritisasi)
8. [Kontrak API](#8-kontrak-api)
9. [Komponen Frontend (App.svelte)](#9-komponen-frontend)
10. [Stack Teknologi & Dependensi](#10-stack-teknologi)
11. [Cara Menjalankan Proyek](#11-cara-menjalankan-proyek)
12. [Roadmap Pengembangan](#12-roadmap-pengembangan)

---

## 1. Ringkasan Proyek

**Pantau Hutan** adalah aplikasi *offline-first* untuk membantu Kesatuan Pengelolaan Hutan (KPH) memprioritaskan tindak lanjut terhadap ribuan titik alert deforestasi dari Global Forest Watch (GFW).

### Masalah yang Diselesaikan
- Analis KPH menerima CSV berisi ribuan alert setiap bulan, tetapi tidak tahu mana yang harus ditindaklanjuti terlebih dahulu.
- Tidak ada tools yang bekerja **offline** di komputer kantor KPH yang minim koneksi internet.

### Solusi
- Aplikasi menerima CSV dari GFW → menganalisis secara lokal → menampilkan **grid prioritas** di peta berwarna merah (kritis) hingga hijau (rendah).

### Dua Mode Analisis
| Mode | Parameter Grid | Fokus |
|---|---|---|
| `pantau_jejak` | 5 km × 5 km | Deteksi ilegalitas berdasarkan batas kawasan & konsesi |
| `lanskap` | 5 km × 5 km (lalu 1 km) | Concern Score berbobot (kawasan konservasi = 2×) |

---

## 2. Arsitektur Sistem

```
┌─────────────────────────────────────────────────────────┐
│                    Browser (Port 5173)                  │
│              SvelteKit + Leaflet.js Frontend            │
└──────────────────────┬──────────────────────────────────┘
                       │ HTTP (fetch)
                       ▼
┌─────────────────────────────────────────────────────────┐
│                 FastAPI Backend (Port 8000)              │
│  POST /api/analyze → BackgroundTask → spatial.py        │
│  GET  /api/status/{job_id}                              │
│  GET  /api/result/{job_id}                              │
└──────────┬─────────────────────────┬────────────────────┘
           │                         │
           ▼                         ▼
  CSV Upload (temp)         Data Referensi Lokal
  /data/temp_*.csv          /data/*.gpkg + *.tif
```

**Prinsip Utama:**
- Backend **tidak pernah memblokir** — semua komputasi berjalan di thread terpisah (`asyncio.to_thread`).
- Frontend **polling** status setiap 2 detik hingga job selesai.
- Semua data referensi bersifat **lokal** (tidak perlu internet saat analisis).

---

## 3. Struktur Folder Proyek

```
C:/Prioritisasi_Alert/
├── backend/
│   ├── main.py                  ← Entry point FastAPI server
│   ├── requirements.txt         ← Dependensi Python
│   ├── utils/
│   │   └── spatial.py           ← SEMUA logika geospasial ada di sini
│
├── frontend/
│   ├── src/
│   │   ├── App.svelte           ← Komponen utama UI + logika polling
│   │   └── app.css              ← Global CSS (dark theme, glassmorphism)
│   ├── package.json
│   └── vite.config.js
│
└── data/                        ← DATA REFERENSI (WAJIB ADA)
    ├── kawasan_hutan_kph.gpkg
    ├── izin_konsesi.gpkg
    ├── jaringan_jalan.gpkg
    └── srtm_elevasi.tif         ← Opsional
```

---

## 4. Standar Data Referensi

> ⚠️ **WAJIB:** Semua file `.gpkg` harus menggunakan CRS **EPSG:4326 (WGS84)**. File dengan CRS berbeda akan menyebabkan kegagalan `spatial join`.

### 4.1 `kawasan_hutan_kph.gpkg` — Batas Kawasan Hutan

**Fungsi di Backend:** Filter utama — hanya alert yang berada **di dalam** kawasan ini yang diproses.

```python
# Baris di spatial.py yang menggunakan file ini:
alerts_in_forest = gpd.sjoin(alerts, kawasan, how="inner", predicate="within")
```

| Kolom | Tipe | Wajib | Nilai Valid |
|---|---|:---:|---|
| `geometry` | Polygon/MultiPolygon | ✅ | Batas kawasan |
| `nama_kawasan` | String | ✅ | `"KPHL..."` |
| `fungsi` | String | ✅ | `"Hutan Lindung"`, `"Hutan Produksi"`, `"Hutan Produksi Terbatas"`, `"Hutan Konservasi"` |
| `luas_ha` | Float | ⬜ | Luas dalam hektar |
| `sk_penetapan` | String | ⬜ | `"SK.342/Menhut-II/2011"` |

**Bobot di Concern Score (mode `lanskap`):**
- `Hutan Konservasi` atau `Hutan Lindung` → bobot **2×**
- `Hutan Produksi` atau `Hutan Produksi Terbatas` → bobot **1×**

---

### 4.2 `izin_konsesi.gpkg` — Batas Izin Konsesi

**Fungsi di Backend:** Menentukan status **Ilegal** (alert di luar konsesi) atau **Legal** (alert di dalam konsesi).

```python
# Baris di spatial.py yang menggunakan file ini:
alerts_with_konsesi = gpd.sjoin(alerts_in_forest, konsesi, how="left", predicate="within")
alerts_with_konsesi['status_legalitas'] = alerts_with_konsesi['index_right'].apply(
    lambda x: "Legal" if pd.notnull(x) else "Ilegal"
)
```

| Kolom | Tipe | Wajib | Nilai Valid |
|---|---|:---:|---|
| `geometry` | Polygon/MultiPolygon | ✅ | Batas konsesi |
| `pemegang_izin` | String | ✅ | `"Gapoktanhut..."` |
| `jenis_izin` | String | ✅ | `"IUPHHK-HA"`, `"IUPHHK-HTI"`, `"IUPHHK-RE"`, `"Perhutanan Sosial"`, `"IPPKH"` |
| `no_izin` | String | ⬜ | `"SK.55/Menhut-II/2020"` |
| `luas_ha` | Float | ⬜ | Luas konsesi |

---

### 4.3 `jaringan_jalan.gpkg` — Jaringan Jalan

**Fungsi di Backend:** Menghitung jarak setiap alert ke jalan terdekat. Jarak ≤ 500 m = risiko akses **TINGGI**.

```python
# Baris di spatial.py yang menggunakan file ini:
alerts_projected = alerts_with_konsesi.to_crs("EPSG:3857")
roads_projected = roads.to_crs("EPSG:3857")
alerts_with_konsesi['dist_road'] = alerts_projected.geometry.apply(
    lambda pt: roads_projected.distance(pt).min()
)
```

| Kolom | Tipe | Wajib | Nilai Valid |
|---|---|:---:|---|
| `geometry` | LineString/MultiLineString | ✅ | Segmen jalan |
| `kelas_jalan` | String | ✅ | `"Jalan Arteri"`, `"Jalan Kolektor"`, `"Jalan Lokal"`, `"Jalan Setapak"`, `"Jalan lain"` |


---

### 4.4 `srtm_elevasi.tif` — Data Raster Elevasi (SRTM)

**Fungsi di Backend:** Mengambil nilai elevasi di setiap titik alert (opsional).

**Cara Download:** [USGS EarthExplorer](https://earthexplorer.usgs.gov) atau [OpenTopography](https://opentopography.org)

```python
# Baris di spatial.py yang menggunakan file ini:
with rasterio.open(dem_path) as src:
    coord_list = [(x, y) for x, y in zip(alerts.geometry.x, alerts.geometry.y)]
    alerts['elevation'] = [val[0] for val in src.sample(coord_list)]
# Jika file tidak ada → alerts['elevation'] = 0 (tidak error)
```

| Properti | Nilai |
|---|---|
| Format | GeoTIFF (`.tif`) |
| CRS | EPSG:4326 (WGS84) |
| Resolusi | ~30m (SRTM-1) atau ~90m (SRTM-3) |
| Band | 1 band (elevasi dalam meter, Int16 atau Float32) |
| NoData | `-32768` (Int16) atau `-9999` (Float32) |

---

### 4.5 Ringkasan: Akibat Jika File Tidak Ada

| File | Akibat Jika Hilang |
|---|---|
| `kawasan_hutan_kph.gpkg` | ❌ **Fatal** — Error, semua alert terbuang |
| `izin_konsesi.gpkg` | ❌ **Fatal** — Error saat spatial join |
| `jaringan_jalan.gpkg` | ❌ **Fatal** — Error saat hitung jarak |
| `srtm_elevasi.tif` | ⚠️ **Opsional** — Kolom `elevation` diisi `0`, proses jalan terus |

---

## 5. Skema Input CSV GFW

File CSV yang diunggah harus merupakan **GFW Integrated Disturbance Alerts** (`deforestation_alerts__count.csv`).

### Kolom yang Digunakan Backend

| Kolom di File GFW | Tipe | Dipetakan ke | Keterangan |
|---|---|---|---|
| `latitude` | Float | `geometry.y` | Koordinat WGS84 |
| `longitude` | Float | `geometry.x` | Koordinat WGS84 |
| `gfw_integrated_dist_alerts__date` | YYYY-MM-DD | `alert_date` | Digunakan untuk filter rentang waktu |
| `gfw_integrated_dist_alerts__confidence` | String | `confidence` | Difilter: hanya `high` dan `highest` |
| `area_ha` | Float | `area_ha` | Jika tidak ada, diisi otomatis `0.01` Ha/pixel (resolusi 10x10m) |

### Contoh Baris CSV
```csv
latitude,longitude,gfw_integrated_dist_alerts__date,...,gfw_integrated_dist_alerts__confidence
-5.50275,104.44905,2026-03-08,...,high
-5.50285,104.44905,2024-07-21,...,highest
```

---

## 6. Alur Kerja Backend

File utama: `backend/utils/spatial.py`

### Fungsi `process_alerts()`

Urutan eksekusi dari atas ke bawah:

```
Step 1: Baca CSV → rename kolom GFW ke nama internal
Step 2: Filter confidence = ['high', 'highest']
Step 3: Filter tanggal >= (hari ini - rentang_bulan)
Step 4: Baca 3 file .gpkg (kawasan, konsesi, jalan)
Step 5: Spatial join alerts ↔ kawasan (filter: hanya yang "within")
Step 6: Spatial join alerts ↔ konsesi (left join → kolom status_legalitas)
Step 7: Hitung dist_road untuk setiap alert (proyeksi EPSG:3857)
Step 8: Sample elevasi dari SRTM (skip jika file tidak ada)
Step 9: Return GeoDataFrame yang sudah diperkaya
```

### Fungsi `create_grid_prioritization()`

```
Step 1: Buat fishnet grid 5x5 km di atas bounding box alerts (proyeksi UTM)
Step 2: Spatial join alerts → grid
Step 3: Agregasi per grid: sum(area_ha), count(alert)
Step 4: Hitung Z-Score dari alert_count
Step 5: Hitung Concern Score = area_ha × (1 + z_score/10)
Step 6: Klasifikasi Jenks Natural Breaks → 5 kelas:
        Critical / High / Medium / Low / Very Low
Step 7: Konversi kembali ke EPSG:4326
Step 8: Return GeoDataFrame grid
```

---

## 7. Algoritma Prioritisasi

> **Referensi:** Nathania et al. (2022). *Metode Prioritisasi Peringatan Terkini Perubahan Tutupan Pohon (GLAD Alert) untuk Berbagai Kasus di Indonesia.* WRI Indonesia.

---

### 7.1 Mode `pantau_jejak` — Pembalakan Hutan Ilegal

Berdasarkan TN_GLAD Use Cases v5, mode Pantau Jejak **tidak menggunakan Concern Score**. Pemeringkatan dilakukan **hanya berdasarkan luas area indikasi ilegal** per grid 5×5 km.

**Alasan:** Status legal/ilegal bersifat biner (0/1), tidak ada nilai di antaranya, sehingga tidak perlu pembobotan tambahan.

**Urutan Analisis:**
```
1. Kumpulkan GLAD Alert periode 3 bulan (standar operasional Pantau Jejak)
2. Filter alert di dalam kawasan hutan (HK, HL, HP) dengan tutupan hutan aktual
3. Tentukan status legalitas setiap alert (lihat Tabel Legalitas di 7.3)
4. Hanya alert ILEGAL yang dianalisis lebih lanjut
5. Kelompokkan alert ilegal dalam grid 5×5 km menggunakan Z-Score
6. Grid yang berdampingan digabung menjadi cluster jika kegiatan ilegal
   mencakup lebih dari satu grid (proses manual/semi-otomatis)
7. Ranking 10 grid teratas berdasarkan: TOTAL LUAS ILEGAL (Ha) per grid/cluster
```

**Implementasi Python:**
```python
# Ranking Pantau Jejak: berdasarkan LUAS, bukan concern score
grid_illegal = alerts[alerts['status_legalitas'] == 'Ilegal']

grid_ranked = grid_illegal.groupby('grid_id').agg(
    total_luas_ha=('area_ha', 'sum'),
    jumlah_alert=('alert_date', 'count')
).reset_index()

# Hitung Z-Score untuk clustering statistik
from scipy.stats import zscore
grid_ranked['z_score'] = zscore(grid_ranked['jumlah_alert']).fillna(0)

# Ranking berdasarkan luas (BUKAN concern score)
grid_ranked = grid_ranked.sort_values('total_luas_ha', ascending=False)
grid_ranked['rank'] = range(1, len(grid_ranked) + 1)
```

---

### 7.2 Mode `lanskap` — Pemantauan Lanskap (Concern Score)

Mode lanskap menggunakan **Concern Score** yang diadopsi dari metode *Places to Watch* (Weisse et al. 2017) dengan penyesuaian WRI Indonesia.

#### Formula Concern Score

```
Final Score per Grid = Jumlah GLAD Alert dalam Grid × Concern Score Grid
```

Di mana **Concern Score** adalah rata-rata gabungan dari **proporsi area kawasan berbobot** dan **area tutupan lahan berbobot** dalam setiap grid:

```
Concern Score Kawasan = (Luas_Konservasi_dalam_Grid × 2) + (Luas_Lindung_dalam_Grid × 2) + (Luas_Produksi_dalam_Grid × 1) / Luas_Total_Grid
Concern Score Tutupan = (Luas_Hutan_Primer × 3) + (Luas_Hutan_Sekunder × 2) + (Luas_Lainnya × 1) / Luas_Total_Grid

Concern Score Final   = (Concern Score Kawasan + Concern Score Tutupan) / 2
```

**Bobot per Tipe Kawasan (dari TN_GLAD v5):**

| Tipe Kawasan | Bobot | Alasan |
|---|:---:|---|
| Hutan Konservasi (HK) | **2×** | Perambahan cenderung kecil-kecil, perlu kepekaan lebih |
| Hutan Lindung (HL) | **2×** | Perambahan cenderung kecil-kecil, perlu kepekaan lebih |
| Lahan Gambut Terdegradasi | **2×** | Risiko kebakaran sangat tinggi |
| Hutan Produksi (HP/HPT) | **1×** | Bobot standar |

**Bobot per Tipe Tutupan Lahan:**

| Tipe Tutupan | Bobot | Alasan |
|---|:---:|---|
| Hutan Primer | **3×** | Deforestasi di hutan perawan memiliki dampak ekologis tertinggi |
| Hutan Sekunder | **2×** | Hutan hasil regenerasi, tetap kritis |
| Semak/Lainnya | **1×** | Area yang sudah terbuka / non-hutan lebat |

**Implementasi Python:**
```python
def hitung_concern_score(grid_gdf, kawasan_gdf, tutupan_gdf):
    """
    Hitung concern score berdasarkan proporsi area kawasan berbobot dalam grid.
    Ref: TN_GLAD Use Cases v5, hal. 10-11
    """
    # ... proses intersect geospasial kawasan dan tutupan
    # concern_score = (kaw_score + tut_score) / 2
    # final_score = jumlah_alert × concern_score
    return grid_gdf
```

---

### 7.3 Klasifikasi Jenks Natural Breaks

Setelah mendapatkan `final_score`, grid diklasifikasikan ke **5 kelas** menggunakan Jenks Natural Breaks:

| Kelas (Indonesia) | Label di Kode | Tindak Lanjut |
|---|---|---|
| Sangat Genting | `Critical` | Verifikasi lapangan segera |
| Genting | `High` | Verifikasi lapangan dalam 1 minggu |
| Cukup Genting | `Medium` | Verifikasi citra satelit |
| Kurang Genting | `Low` | Pantau secara berkala |
| Tidak Genting | `Very Low` | Arsip, tidak perlu tindak lanjut segera |

> **Catatan TN_GLAD v5:** Grid kelas *Cukup Genting, Genting, dan Sangat Genting* (10–20 sel) dipilih untuk verifikasi awal menggunakan citra satelit resolusi tinggi.

**Implementasi Python:**
```python
import jenkspy

def klasifikasi_jenks(grid_gdf, score_col='final_score', n_classes=5):
    scores = grid_gdf[score_col].dropna()
    unique_vals = scores.unique()

    if len(unique_vals) < n_classes:
        # Fallback jika data tidak cukup variatif
        grid_gdf['priority_class'] = 'Very Low'
        mask = grid_gdf[score_col] > 0
        grid_gdf.loc[mask, 'priority_class'] = 'Medium'
        return grid_gdf

    breaks = jenkspy.jenks_breaks(scores, n_classes=n_classes)
    labels = ['Very Low', 'Low', 'Medium', 'High', 'Critical']
    grid_gdf['priority_class'] = pd.cut(
        grid_gdf[score_col],
        bins=breaks,
        labels=labels,
        include_lowest=True
    )
    return grid_gdf
```

---

### 7.4 Tabel Legalitas Deforestasi (Lengkap)

Berdasarkan **UU No. 18 Tahun 2013** tentang Pencegahan dan Pemberantasan Perusakan Hutan:

| Kawasan Hutan | Izin yang Dikeluarkan | Ada GLAD Alert? | Status Legalitas |
|---|---|:---:|---|
| Hutan Konservasi (HK) | Perhutanan Sosial (dilarang tebang kayu) | Ya | **ILEGAL** |
| Hutan Konservasi (HK) | Tidak ada izin | Tidak | N/A |
| Hutan Lindung (HL) | Perhutanan Sosial (dilarang tebang kayu) | Ya | **ILEGAL** |
| Hutan Lindung (HL) | IPPKH (diizinkan tebang) | Ya | Legal |
| Hutan Lindung (HL) | Tidak ada izin | Tidak | N/A |
| Hutan Produksi (HP/HPT/HPK) | Izin Perhutanan Sosial (boleh tebang) | Ya | Legal |
| Hutan Produksi (HP/HPT/HPK) | IPPKH (boleh tebang) | Ya | Legal |
| Hutan Produksi (HP/HPT/HPK) | IUPHHK-HA (tebang pilih) | Ya | Legal |
| Hutan Produksi (HP/HPT/HPK) | IUPHHK-HTI (tebang bersih) | Ya | Legal |
| Hutan Produksi (HP/HPT/HPK) | IUPHHK-RE (tebang terbatas) | Ya | Legal |
| Hutan Produksi (HP/HPT/HPK) | **Di luar wilayah konsesi** | Ya | **ILEGAL** |

**Implementasi Python:**
```python
def tentukan_legalitas(row):
    """
    Menentukan status legalitas berdasarkan kombinasi kawasan + konsesi.
    Ref: Tabel 2, TN_GLAD Use Cases v5
    """
    kawasan = row.get('fungsi', '')
    dalam_konsesi = pd.notnull(row.get('jenis_izin'))
    jenis_izin = row.get('jenis_izin', '')

    if kawasan in ['Hutan Konservasi', 'Hutan Lindung']:
        if jenis_izin == 'IPPKH':
            return 'Legal'  # IPPKH mengizinkan penebangan di HL
        return 'Ilegal'  # Semua izin lain di HK/HL = ilegal untuk tebang

    # Hutan Produksi
    if dalam_konsesi:
        return 'Legal'  # Semua konsesi valid di HP = legal
    return 'Ilegal'  # Di luar konsesi = ilegal
```

---

### 7.5 Grid 1×1 km (Tahap Kedua — Mode Lanskap)

Setelah mendapatkan 10–20 sel grid 5×5 km tergenting, dilakukan penyempurnaan dengan grid 1×1 km:

```
1. Terapkan grid 1×1 km hanya di dalam 10-20 sel grid 5×5 km yang lolos kurasi
2. Eliminasi sel 1×1 km yang bertampalan dengan area konsesi
3. Hitung kepadatan (densitas) GLAD Alert dalam setiap sel 1×1 km
4. Sel dengan kepadatan tertinggi = Area Verifikasi Lapangan
```

> ✅ **Status:** Fitur ini telah diimplementasikan sepenuhnya pada mode **Landscape Monitoring**. Sistem secara otomatis akan mengganti grid 5×5 km dengan grid 1×1 km yang telah dikurasi dan dibersihkan dari area konsesi untuk keperluan area verifikasi lapangan.
---

## 8. Kontrak API

### `POST /api/analyze`
```
Request: multipart/form-data
  - file     : File CSV GFW
  - inisiatif: "pantau_jejak" | "lanskap"
  - rentang  : 1 | 3 | 6 | 12 (bulan)

Response 202:
  { "job_id": "uuid-string", "status": "queued" }
```

### `GET /api/status/{job_id}`
```
Response 200:
  {
    "status"  : "processing" | "done" | "error",
    "progress": 0 - 100,
    "message" : "Teks status untuk ditampilkan ke user"
  }
```

### `GET /api/result/{job_id}`
```
Response 200:
  {
    "geojson": { ...GeoJSON FeatureCollection grid... },
    "summary": {
      "total_alerts": 1234,
      "top10": [
        { "grid_id": 42, "concern_score": 9.8, "priority_class": "Critical" },
        ...
      ]
    }
  }
```

### `GET /api/export/{job_id}?format=kml`
```
Response: File download (KML/KMZ)
Status: Belum diimplementasikan (placeholder)
```

### Progress Stages
| Progress | Pesan |
|:---:|---|
| 10% | Menganalisis tumpang susun kawasan... |
| 60% | Menghitung skor prioritas grid... |
| 100% | Analisis selesai. |

---

## 9. Komponen Frontend

File utama: `frontend/src/App.svelte`

### State Variables
```javascript
let results        = null;      // Hasil analisis dari /api/result
let currentFile    = null;      // File CSV yang tersimpan untuk re-analisis
let selectedInisiatif = 'pantau_jejak'; // Dikirim ke backend
let selectedRentang   = 1;             // Bulan (1 | 3 | 6)
let isUploading    = false;     // Tampilkan progress bar
let uploadProgress = 0;         // 0-100
let mapLayers      = [];        // Referensi layer Leaflet untuk cleanup
let isMinimized    = false;     // State panel "Top Priority Grids"
```

### Alur Logika Frontend
```
User pilih file CSV
  → handleFileUpload() → simpan ke currentFile → panggil runAnalysis()

runAnalysis():
  1. Hapus layer peta lama (mapLayers)
  2. POST /api/analyze dengan FormData (file + inisiatif + rentang)
  3. Simpan job_id
  4. Mulai polling GET /api/status setiap 2 detik
  5. Saat status = "done" → GET /api/result → render GeoJSON ke peta
  6. Auto-fitBounds ke area hasil

User klik "Apply Filter":
  → runAnalysis() dengan currentFile + nilai filter terbaru
  (Tidak perlu upload ulang)
```

### Warna Grid di Peta
| priority_class | Warna | Hex |
|---|---|---|
| Critical | Merah | `#ef4444` |
| High | Oranye | `#f97316` |
| Medium | Kuning | `#eab308` |
| Low | Hijau | `#22c55e` |
| Very Low / No Alerts | Biru | `#3b82f6` |

---

## 10. Stack Teknologi

### Backend (`/backend/requirements.txt`)
```
fastapi
uvicorn
python-multipart
geopandas
rasterio
jenkspy
scikit-learn
scipy
pandas
shapely
aiosqlite
fiona
```

### Frontend (`/frontend/package.json`)
```json
{
  "devDependencies": {
    "svelte": "^5.55.4",
    "vite": "^8.0.0"
  },
  "dependencies": {
    "leaflet": "^1.9.4",
    "lucide-svelte": "^0.477.0"
  }
}
```

### Sistem yang Dibutuhkan
| Komponen | Minimum | Rekomendasi |
|---|---|---|
| CPU | 4 Core | 8 Core |
| RAM | 8 GB | 16 GB |
| Storage | 50 GB SSD | 512 GB SSD |
| OS | Windows 10 64-bit | Windows 11 64-bit |
| Python | 3.11+ | 3.13 |
| Node.js | 18+ | 22+ |

---

## 11. Cara Menjalankan Proyek

### Langkah 0: Siapkan Data Simulasi (Jika Data Asli Belum Ada)
```bash
# Dari folder C:/Prioritisasi_Alert
python3 backend/scripts/generate_mock_data.py
# Script akan otomatis mendeteksi lokasi dari CSV GFW yang ada di folder data/
```

### Langkah 1: Jalankan Backend
```bash
# Terminal 1 — dari folder C:/Prioritisasi_Alert/backend
pip install -r requirements.txt   # Hanya pertama kali
python3 main.py

# Sukses jika muncul:
# INFO: Uvicorn running on http://0.0.0.0:8000
```

### Langkah 2: Jalankan Frontend
```bash
# Terminal 2 — dari folder C:/Prioritisasi_Alert/frontend
npm install      # Hanya pertama kali
npm run dev

# Sukses jika muncul:
# ➜  Local:   http://localhost:5173/
```

### Langkah 3: Uji Coba di Browser
1. Buka `http://localhost:5173`
2. Di sidebar kiri, klik area upload → pilih file CSV GFW
3. Pilih inisiatif dan rentang waktu di filter bar atas
4. Klik **Apply Filter** atau tunggu proses otomatis
5. Grid prioritas akan muncul di peta (merah = kritis)

### Troubleshooting Umum
| Error | Penyebab | Solusi |
|---|---|---|
| `ModuleNotFoundError: fastapi` | Python yang dipakai salah | Gunakan `python3` bukan `python` |
| `index_right cannot be a column` | Duplikasi spatial join | Sudah diperbaiki di versi ini |
| `NaN or None not allowed` | Data seragam/kosong | Sudah ada fallback di versi ini |
| Grid muncul cuma 1 | Filter waktu terlalu ketat | Ganti ke "Last 2 Months" atau "Last 6 Months" |
| Grid di luar area alert | Data GPKG koordinat berbeda | Jalankan ulang `generate_mock_data.py` |

---

## 12. Roadmap Pengembangan

### Status Saat Ini

| Fitur | Status |
|---|---|
| Upload CSV GFW | ✅ Selesai |
| Filter waktu (1/2/6/12 bulan) | ✅ Selesai |
| Filter inisiatif (pantau_jejak/lanskap) | ✅ Selesai |
| Spatial join kawasan & konsesi | ✅ Selesai |
| Kalkulasi Z-Score & Jenks | ✅ Selesai |
| Render grid di peta Leaflet | ✅ Selesai |
| Panel "Top Priority Grids" (minimize) | ✅ Selesai |
| Export KML/KMZ  ✅ Selesai |
| Export PDF laporan | ⏳ Belum |
| Autentikasi (login) | ⏳ Belum |
| Simpan riwayat di SQLite | ⏳ Belum |
| Deploy via Docker | ⏳ Belum |

### Fase Selanjutnya

**Fase 3 — Export & Laporan:**
- [ ] Implementasi endpoint `GET /api/export/{job_id}?format=kml`
- [ ] Generate KML dengan marker berwarna berdasarkan `priority_class`
- [ ] Template laporan PDF dengan tabel Top 10 Grid

**Fase 4 — Deployment:**
- [ ] Buat `Dockerfile` untuk backend dan frontend
- [ ] Konfigurasi `docker-compose.yml`
- [ ] Bundle Docker image ke file `.tar` untuk instalasi offline

---

## Referensi

1. GFW Integrated Disturbance Alerts — [globalforestwatch.org](https://www.globalforestwatch.org)
2. Metode Prioritisasi GLAD Alert — ResearchGate, 2022
3. SRTM Data Download — [USGS EarthExplorer](https://earthexplorer.usgs.gov)
4. GeoPandas Documentation — [geopandas.org](https://geopandas.org)
5. Jenkspy (Jenks Natural Breaks) — [github.com/mthh/jenkspy](https://github.com/mthh/jenkspy)