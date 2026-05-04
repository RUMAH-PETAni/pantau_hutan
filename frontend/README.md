# **🌲 Pantau Hutan**

### **Sistem Pintar Penentu Skala Prioritas Deforestasi**

**Pantau Hutan** adalah sebuah aplikasi komputer yang dirancang untuk membantu petugas Kesatuan Pengelolaan Hutan (KPH) dalam menghadapi "banjir data". Setiap bulannya, satelit mengirimkan ribuan titik peringatan (alert) potensi penebangan hutan. Tanpa alat ini, petugas akan kesulitan menentukan titik mana yang harus didatangi terlebih dahulu di lapangan.

Aplikasi ini bekerja secara **offline** (tidak butuh internet saat mengolah data), 

---

## **🧐 Masalah & Solusi**

* **Masalah:** Data dari satelit (Global Forest Watch) berjumlah ribuan. Petugas tidak mungkin mengecek semuanya karena keterbatasan personil, biaya bensin, dan waktu.  
* **Solusi:** Aplikasi menyaring ribuan titik tersebut dan membaginya ke dalam kotak-kotak (grid) berukuran 5 km. Aplikasi kemudian memberi warna pada kotak tersebut: **Merah** untuk yang paling gawat dan **Hijau** untuk yang risiko rendah.

---

## **🛠️ Bagaimana Sistem Ini Menentukan Prioritas? (Metodologi)**

Ini adalah bagian paling penting. Sistem tidak hanya menghitung jumlah titik penebangan, tetapi juga melihat konteks lokasinya menggunakan dua metode utama:

### **1. Mode "Pantau Jejak" (Fokus pada Ilegalitas)**

Mode ini digunakan jika tujuan utamanya adalah memberantas **penebangan liar (illegal logging)**.

* **Cara Kerja:** Sistem akan membuang semua titik penebangan yang berada di area yang memiliki izin resmi (seperti area konsesi izin pemanfaatan kawasan hutan yang sah).  
* **Penentu Utama:** Semakin luas area penebangan yang **tidak berizin** dalam satu kotak 5 km, maka kotak tersebut akan semakin diprioritaskan (masuk kategori Merah/Sangat Genting).

### **2. Mode "Lanskap" (Fokus pada Nilai Konservasi)**

Mode ini lebih canggih karena menggunakan **Concern Score** (Skor Kepedulian). Sistem akan memberikan "bobot" lebih berat pada lokasi yang secara alamiah sangat berharga.

**Faktor yang membuat skor menjadi tinggi (semakin prioritas):**

* **Status Kawasan:** Penebangan di **Hutan Lindung** atau **Taman Nasional** akan dianggap **2 kali lebih gawat** dibandingkan penebangan di Hutan Produksi.  
* **Jenis Hutan:** Kerusakan di **Hutan (Primer)** diberi skor **3 kali lebih tinggi** karena dampak lingkungannya jauh lebih besar daripada semak belukar.  
* **Aksesibilitas:** Jika lokasi penebangan dekat dengan **jalan** (jarak kurang dari 500 meter), sistem menganggap risiko penyebaran kerusakan akan lebih cepat, sehingga skornya naik.

---

## **📊 Memahami Hasil Analisis (Warna Grid)**

Setelah sistem selesai menghitung, peta akan menampilkan kotak-kotak dengan warna berikut:

| Warna | Klasifikasi | Arti bagi Petugas |
| :---- | :---- | :---- |
| 🔴 **Merah** | **Sangat Genting** | Harus segera diverifikasi secepatnya |
| 🟠 **Oranye** | **Genting** | Verifikasi lapangan harus dilakukan maksimal dalam bulan yang sama. |
| 🟡 **Kuning** | **Cukup Genting** | Cukup pantau dulu lewat citra satelit resolusi tinggi. |
| 🟢 **Hijau** | **Rendah** | Pantau secara berkala saja. |
| 🔵 **Biru** | **Sangat Rendah** | Tidak ada aktivitas mencurigakan yang mendesak. |

---

## 

## **💡 Mengapa Ini Penting untuk KPH?**

1. **Efisiensi Anggaran:** Uang bensin dan uang harian petugas hanya digunakan untuk mendatangi lokasi yang memang paling kritis.  
2. **Transparansi:** Keputusan untuk patroli ke suatu wilayah didasarkan pada data dan perhitungan ilmiah, bukan sekadar tebakan.  
3. **Bekerja Tanpa Internet:** Analisis dilakukan langsung di laptop/PC kantor. Petugas hanya butuh internet sekali saja saat mengunduh data bulanan dari satelit.

---



