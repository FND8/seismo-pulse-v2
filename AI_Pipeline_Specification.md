# Spesifikasi Teknis & Laporan Kesiapan AI Pipeline — SeismoPulse v3 (Revisi R1–R10)

**Untuk:** Muhammad Alif Fahmi Jati (Project Manager)  
**Dari:** William Salomo Girsang (AI Engineer)  
**Tanggal:** 10 Desember 2026  
**File Notebook:** `SeismoPulse_v3_AI_Comparison.ipynb` *(Self-Contained Google Colab Notebook)*  
**Acuan:** `PRD SeismoPulse Stage 3 (Revisi — PWM 200, Beban Koin, 18 Sesi)`, `Panduan integrasi SeismoPulse.md`, `Arahan_William_AI_Pipeline.md`, & `Feedback PM untuk Spesifikasi AI Pipeline v3 (R1–R10)`

---

## 1. Ringkasan Status untuk Project Manager (Tindak Lanjut W1–W7 & R1–R10)

Seluruh poin arahan **W1–W7** dan seluruh revisi **Feedback PM (`R1–R10`)** telah diimplementasikan pada `SeismoPulse_v3_AI_Comparison.ipynb` dan dokumen spesifikasi ini.

| Poin Kirim Balik ke PM | Status | Keterangan |
| :--- | :---: | :--- |
| **1. Spesifikasi versi revisi (`R1–R10`)** | ✅ Selesai | Dokumen ini beserta `SeismoPulse_v3_AI_Comparison.ipynb` telah diperbarui untuk seluruh poin `R1–R10`. |
| **2. Konfirmasi durasi sesi (`R6`)** | ✅ **Terkonfirmasi (60 detik/sesi)** | **60 detik/sesi** menghasilkan ~27 baris bersih/sesi (~162 baris bersih/kelas dari 6 sesi; cadangan **+62 baris/kelas atau ~38%** di atas batas `W1` 100 baris/kelas). Rincian hitungan di Bagian 2. |
| **3. Hasil Audit `W4` (CSV uji coba Farrell)** | ⏳ Menunggu CSV | Detektor otomatis `[AUDIT W4 — PASS / WARNING]` aktif di Bagian 2 notebook; siap langsung dijalankan begitu CSV uji coba 1 sesi dari Farrell diterima. |
| **4. Pilihan `W5` (Metodologi Tuning)** | ✅ **Opsi A** | Memilih **Opsi A (Grid Ringkas)** karena pada target 6 sesi/kelas, *Nested 5-Fold CV* (Opsi B) hanya menyisakan 4–5 sesi/kelas di *inner fold* sehingga rawan fold tidak seimbang. |
| **5. Artefak data lengkap (setelah 18 sesi masuk)** | ⏳ Menunggu Data | Notebook otomatis mengekspor `model.joblib`, `model_comparison_seismopulse.csv` (termasuk `Train vs CV F1 (Gap)`), 5 grafik 300 DPI (termasuk `feature_importance_seismopulse.png`), `data_distribution_before_after.csv` (`R1` — Tabel 8 & 9), `outlier_inspection_summary.csv` (`W6`), `handover_5_samples_check.csv`, pasangan kelas tertukar (`R8`), dan versi `scikit-learn`. |

> **Catatan Kejujuran Data:** Notebook menolak berjalan tanpa CSV rekaman sensor asli. Seluruh angka performa pada laporan `.docx` dan video demo nantinya 100% berasal dari eksekusi notebook terhadap dataset sensor fisik asli.

---

## 2. Kondisi Pengambilan Data, Konfirmasi Durasi Sesi (`R4`, `R6`) & Kontrak 12 Fitur (`FEATURES`)

### Kondisi Pengambilan Data & Batasan Model (`R4`)
- **Kecepatan Motor:** Satu level tetap, **PWM 200**, untuk seluruh **18 sesi** (**6 sesi per kelas**). RPM diukur dan dicatat pada setiap sesi (`session_notes.csv` berisi `session_id` dan `rpm`).
- **Beban Ketidakseimbangan (Koin Rp1.000 = 4,5 g):**
  - `HEALTHY`: Tanpa koin (kondisi normal).
  - `WATCH`: **1 koin** (4,5 g).
  - `MAINTENANCE`: **2 koin** (9,0 g), atau **3 koin** (13,5 g) jika hasil kalibrasi belum terpisah cukup jelas.
- **Batasan Ruang Lingkup Model:** Karena gaya sentrifugal ketidakseimbangan berbanding lurus dengan kuadrat kecepatan putar, variasi kecepatan dapat menukar karakter `WATCH` dan `MAINTENANCE`. Oleh karena itu, seluruh data direkam pada **PWM 200**, dan **model yang dihasilkan hanya berlaku pada PWM 200** (dicatat eksplisit di laporan dan PRD).

### Konfirmasi Perhitungan Durasi Sesi (`R6`)
- Laju pengiriman telemetri: **1 baris tiap 2 detik**.
- Usulan PM (**60 detik per sesi**):
  - Jumlah baris mentah per sesi: $60 / 2 = \mathbf{30}$ baris ($t = 0, 2, 4, \dots, 58$ detik).
  - Pemotongan transien 5 detik awal ($t < 5$ detik: $t = 0, 2, 4$): membuang **3 baris/sesi** → tersisa **27 baris bersih/sesi**.
  - Total dari **6 sesi per kelas**: $6 \times 27 = \mathbf{162}$ **baris bersih/kelas** (**486 baris bersih total** across 3 kelas).
- **Kesimpulan `R6`:** Durasi **60 detik/sesi sudah cukup dan optimal** — memberikan ruang cadangan **+62 baris/kelas (~38%)** di atas batas minimum `W1` ($\ge 100$ baris bersih/kelas) apabila terdapat baris yang terbuang akibat jitter pengiriman MQTT, nilai nol/NaN, atau filter kurtosis.

### Urutan Resmi 12 Fitur Input Model (`X = df[FEATURES]`)
Identik 100% dengan firmware ESP32 (**Farrell**) dan `app.py` (**Farrell**):

```python
FEATURES = [
    "rms_x", "p2p_x", "kurt_x", "crest_x",
    "rms_y", "p2p_y", "kurt_y", "crest_y",
    "rms_z", "p2p_z", "kurt_z", "crest_z",
]
```

### Pembagian Kolom & Proteksi Anti-Leakage (`R3`)
| Kolom CSV | Masuk ke `X`? | Peran di Pipeline AI |
| :--- | :---: | :--- |
| 12 fitur `FEATURES` (`rms_*`, `p2p_*`, `kurt_*`, `crest_*`) | **YA (`X`)** | Satu-satunya input ke model klasifikasi ML |
| `label` | **YA (`y`)** | Target kelas kondisi fisik (`HEALTHY`, `WATCH`, `MAINTENANCE`) |
| `session_id` | **YA (`groups`)** | Grup pada `StratifiedGroupKFold(n_splits=5)` & batas pemotongan 5 detik awal |
| `timestamp` | Cleaning | Waktu utama per sesi untuk pengurutan dan potong 5 detik transien awal |
| `received_at` | Cadangan (`W3`) | Dipakai otomatis per sesi jika `timestamp` kosong atau tidak naik berurutan (NTP gagal / ESP32 reboot) |
| `pwm` | **TIDAK (Diblokir)** | **Nilainya sama di semua baris (PWM 200), hanya dipakai untuk memastikan sesi valid (cek `R2`)** |
| `temp`, `hum` | **TIDAK (Diblokir)** | Hanya tampilan dashboard; diblokir dari `X` agar tidak terjadi *data leakage* suhu/waktu sesi |

---

## 3. Alur Cleaning, Pengecekan PWM, Inspeksi Outlier & Validasi (`Bagian 2 & 3`)

1. **Audit Nama Kolom Kontrak (`W4`):** Sebelum normalisasi, setiap CSV diperiksa apakah seluruh kolom wajib (`timestamp`, `session_id`, 12 `FEATURES`, `label`) sudah cocok tanpa `COLUMN_MAPPING`. Jika ada nama kolom non-kontrak, notebook mencetak `[AUDIT W4 — WARNING]` beserta daftar kolomnya untuk dilaporkan ke PM.
2. **Pengecekan Validitas `pwm == 200` Tanpa Membuang Data (`R2`):** Notebook memeriksa seluruh baris pada kolom `pwm`. Jika ditemukan baris dengan `pwm != 200`, notebook mencetak peringatan `[PERINGATAN R2 — PWM != 200]` lengkap dengan jumlah baris, nilai PWM yang ditemukan, dan daftar `session_id` terdampak — **tanpa menghapus baris/sesi secara otomatis** agar dilaporkan terlebih dahulu ke PM.
3. **Deteksi Catatan Sesi RPM (`R1`):** Jika file catatan sesi (CSV dengan kolom `session_id` dan `rpm`) ikut diunggah/tersedia di folder data, notebook otomatis menggabungkan nilai `rpm` per `session_id` untuk menghitung **RPM rata-rata** per kelas. Jika belum tersedia, kolom `rpm_rata_rata` diisi penanda `"<isi manual dari catatan sesi>"`.
4. **Rekap Distribusi Sebelum Cleaning (`R1` / `W7` — Tabel 8 Laporan):** Menghitung jumlah sesi, RPM rata-rata, dan jumlah baris **per `label`** pada data mentah.
5. **Resolusi Waktu per Sesi (`W3`):** Memeriksa kelengkapan dan kemonotonikan `timestamp` di tiap `session_id`. Jika kosong atau mundur/konstan, sesi otomatis memakai `received_at`. Parser waktu mendukung detik numerik (`millis()/1000` & Unix epoch), epoch milidetik per-elemen (`> 1e11`), serta string ISO datetime lintas versi `pandas`.
6. **Filter Cleaning (`W2`):**
   - Hapus baris kosong (`NaN` / `Inf`) dan duplikat `(session_id, waktu_efektif, *FEATURES)`.
   - Potong **5 detik pertama** tiap `session_id` (`waktu_efektif - min_waktu_sesi < 5.0` detik).
   - Hapus nilai sensor nol/rusak: `rms <= 0`, `p2p <= 0`, `crest <= 0`, serta **kurtosis Pearson `kurt < 1.0`** (`W2`, sesuai konvensi kurtosis Pearson tanpa dikurangi 3).
7. **Rekap Distribusi Sesudah Cleaning (`R1` / `W7` — Tabel 9 Laporan):** Menyandingkan `sesi_sebelum`, `baris_sebelum`, `sesi_sesudah`, `rpm_rata_rata`, `baris_sesudah`, dan `baris_terbuang` **per `label`** ke `data_distribution_before_after.csv`.
8. **Inspeksi Outlier Tanpa Dihapus (`W6`) & Boxplot (`FR-3`):** Menghitung jumlah outlier ($1.5 \times \text{IQR}$) per fitur per kelas ke `outlier_inspection_summary.csv` dan menampilkannya pada judul tiap subplot **Boxplot 3×4 (300 DPI)** — disertai `assert` agar **0 baris outlier dihapus** karena lonjakan getaran dapat merupakan ciri `MAINTENANCE`.
9. **Validasi Minimum per Kelas (`W1`):** Memastikan setiap kelas (`HEALTHY`, `WATCH`, `MAINTENANCE`) memiliki **$\ge 100$ baris bersih** dan **$\ge 5$ `session_id` unik**. Jika belum terpenuhi, notebook menampilkan tabel rincian baris & sesi per kelas lalu berhenti (`ValueError`).

---

## 4. Metodologi Modeling, `W5` (Opsi A) & Aturan Pemilihan Model (`R7`, `Bagian 4`)

- **Validasi Anti-Leakage:** `StratifiedGroupKFold(n_splits=5)` berdasarkan `session_id` dengan indeks fold yang **100% identik** untuk Decision Tree dan Random Forest.
- **Keputusan Prediksi:** **`argmax` dari `predict_proba()`** (identik dengan `app.py`; ambang ordinal `0.35 / 0.65` telah dihapus).
- **Ruang Hyperparameter Ringkas (`W5` — Opsi A):**
  - **Decision Tree (*Baseline*):** `max_depth` $\in \{4, 6, 8\}$, `min_samples_leaf = 2`, `class_weight = "balanced"`, `random_state = 42` *(3 kandidat)*.
  - **Random Forest (*Kandidat Utama*):** `n_estimators = 100`, `max_depth` $\in \{6, 8\}$, `min_samples_leaf = 2`, `class_weight = "balanced"`, `random_state = 42` *(2 kandidat)*.
- **Target Metrik PRD:**
  - Recall `MAINTENANCE` $\ge 0.90$
  - Precision `MAINTENANCE` $\ge 0.85$
  - Macro F1 $\ge 0.85$
  - Simpangan Baku Antar-Fold (`cv_fold_std`) $\le 0.05$ — dihitung secara eksplisit sebagai **simpangan baku populasi (`ddof=0`) dari `test_macro_f1` pada 5 fold** (`R7`).
- **Aturan Pemilihan 1 Model Pemenang (`R7`):**
  1. **Random Forest** dipilih **hanya jika** `(Recall MAINTENANCE RF > DT ATAU Macro F1 RF > DT)` **dan** `cv_fold_std RF < DT`.
  2. **Aturan Seri (*Tie-Breaker*):** Jika skor metrik utama dan `cv_fold_std` bernilai seri (atau syarat di atas tidak terpenuhi), **Decision Tree** dipilih sebagai pemenang karena arsitekturnya lebih sederhana dan lebih mudah diinterpretasi.
  3. **Jika Tidak Ada Model yang Memenuhi Target PRD:** Model pemenang tetap dipilih menggunakan aturan di atas agar alur evaluasi dan ekspor tetap berjalan, **namun** notebook mencetak peringatan tegas **`TARGET BELUM TERCAPAI`** beserta daftar metrik yang gagal (juga disimpan pada `prd_target_status` & `failed_prd_metrics` di `model.joblib`) agar dilaporkan secara jujur di laporan.

---

## 5. Kontrak Artefak `model.joblib` & Output Serah Terima (`R5`, `R8`, `Bagian 5 & 6`)

### Struktur Isi `model.joblib` (`R5`, `R7`, `R8`)
```python
{
    "model": final_winner_model,          # 1 model pemenang (DT atau RF) terlatih pada seluruh data bersih
    "features": FEATURES,                 # Daftar 12 fitur (dicek: assert b["features"] == FEATURES di app.py)
    "winner_model_name": "...",           # "Decision Tree" atau "Random Forest"
    "selection_reason": "...",            # Alasan pemilihan model untuk laporan
    "prd_target_status": "...",           # "TARGET TERCAPAI" atau "TARGET BELUM TERCAPAI" (R7)
    "failed_prd_metrics": [...],          # Daftar metrik yang gagal target PRD, kosong jika semua lolos (R7)
    "most_confused_pairs": [...],         # Pasangan kelas (aktual -> prediksi) paling sering tertukar dari CM (R8)
    "hyperparameter_selection_method": "W5_Option_A_Compact_Grid_Same_5Fold_SGKF",
    "sklearn_version": "...",             # Versi scikit-learn di Colab (wajib disamakan di laptop Farrell)
    "best_params": {...},
    "winner_cv_metrics": {...},
    "comparison_table": [...],
    "dataset_rows": "<dari hasil run>",   # R5: minimal >= 300 baris (W1 >= 100/kelas; target 60s x 18 sesi ≈ 486 baris bersih)
    "unique_sessions": "<dari hasil run>",# R5: minimal >= 15 sesi (W1 >= 5/kelas; target koleksi = 18 sesi)
    "trained_at_utc": "..."
}
```

### Daftar Output yang Dihasilkan Notebook (`R1`, `R8`)
1. `model.joblib` — Model pemenang + daftar `FEATURES` + metadata lengkap untuk `seismopulse-dashboard/model.joblib`.
2. `handover_5_samples_check.csv` — 5 baris contoh + `predicted_status` & `confidence` untuk **Uji Integrasi #4** di laptop Farrell.
3. `model_comparison_seismopulse.csv` — Tabel perbandingan lengkap *Decision Tree vs Random Forest*, termasuk kolom **`Train vs CV F1 (Gap)`** (untuk melihat indikasi overfitting secara langsung — `R8`).
4. `data_distribution_before_after.csv` — Tabel distribusi **per `label`** (`sesi_sebelum`, `baris_sebelum`, `sesi_sesudah`, `rpm_rata_rata`, `baris_sesudah`, `baris_terbuang`) untuk **Tabel 8 & 9** laporan (`R1`).
5. `outlier_inspection_summary.csv` — Ringkasan jumlah outlier ($1.5 \times \text{IQR}$) per fitur per kelas (`W6`).
6. **Analisis Pasangan Kelas Tertukar (`R8`):** Dicetak otomatis di Bagian 5 (urutan dari yang paling sering salah klasifikasi pada Confusion Matrix) dan disimpan pada `most_confused_pairs` di `model.joblib`.
7. **Lima grafik resolusi 300 DPI:**
   - `feature_boxplots_seismopulse.png` (Boxplot 3×4 + jumlah outlier `W6`)
   - `confusion_matrix_comparison.png` (DT vs RF berdampingan)
   - `metrics_comparison_seismopulse.png` (Bar chart metrik utama + garis target PRD)
   - `confusion_matrix_seismopulse.png` (Confusion Matrix model pemenang)
   - `feature_importance_seismopulse.png` (**Baru — `R8`**: Horizontal bar chart 12 fitur dari model pemenang untuk Bagian 8 laporan)

---

## 6. Bukti Verifikasi Pra-Data *(Uji Pra-Data — Data Simulasi Terisolasi)* (`R10`)

> **Label Uji Pra-Data (`R10`):** Seluruh metrik kecepatan di bawah ini merupakan hasil **uji pra-data (data simulasi terisolasi)** sebelum dataset sensor fisik masuk, bukan angka performa model final. Pada laporan akhir, angka latensi sistem yang digunakan adalah hasil pengujian **T-07 pada hardware nyata**.

Sebelum CSV koleksi asli masuk, notebook telah diuji dengan rangkaian **uji ketahanan terisolasi**:
- **Guard Anti-Dummy & Anti-Sintetis:** Menolak folder kosong (`FileNotFoundError`) dan menolak CSV bertanda `source='SYNTHETIC'` (`ValueError`).
- **Audit `W4` & Cek `R2`:** Mendeteksi otomatis kolom non-kontrak (`ts`, `peak2peak_x`, `kurtosis_y`, `cf_z`) dan mencetak peringatan non-destruktif saat ada `pwm != 200` lengkap dengan daftar `session_id`.
- **Ketahanan Waktu `W3`:** Berhasil beralih ke `received_at` saat `timestamp` kosong maupun saat ESP32 reboot di tengah sesi, serta memotong tepat 5 detik awal pada campuran detik dan epoch milidetik.
- **Cleaning `W2`, Rekap `R1` & Outlier `W6`:** Membuang tepat nilai `NaN`/`Inf`/teks korup, duplikat, nilai nol, dan kurtosis Pearson `< 1.0`; merekap Tabel 8 & 9 per `label` (termasuk penggabungan otomatis `rpm` jika catatan sesi tersedia); serta mempertahankan lonjakan ekstrem `MAINTENANCE`.
- **Guard Minimum `W1` & Aturan `R7`/`R8`:** Berhenti aman dengan rincian per kelas saat `< 100 baris/kelas` atau `< 5 sesi/kelas`; memverifikasi aturan seri → DT, status `TARGET BELUM TERCAPAI`, grafik `feature_importance_seismopulse.png`, kolom `Train vs CV F1 (Gap)`, dan `most_confused_pairs`.
- **Skala & Kompatibilitas `app.py` *(uji pra-data)*:** Lulus beban **3.600 baris (30 sesi)** dalam **7,53 detik** *(uji pra-data)* dengan latensi inferensi **4,35 ms/sampel** *(uji pra-data; laporan akhir memakai hasil **T-07** hardware nyata)*, serta lulus simulasi `load_model()` + `predict_proba` + `argmax` milik `app.py`.

---

## 7. Keputusan Integrasi Terkunci (Firmware: Farrell · Dashboard: Farrell · Hardware: Ilyas · AI: William)
- [x] **12 Fitur & Konvensi Kurtosis:** `FEATURES` urutan X–Y–Z (`rms_*`, `p2p_*`, `kurt_*`, `crest_*`), kurtosis **Pearson** (`>= 1.0`).
- [x] **Kondisi Koleksi (`R4`, `R6`):** Satu kecepatan **PWM 200**, 18 sesi (6/kelas), durasi **60 detik/sesi**, beban koin Rp1.000 (`WATCH` = 1 koin, `MAINTENANCE` = 2–3 koin). Model berlaku khusus pada PWM 200.
- [x] **Field Waktu:** `timestamp` utama + `received_at` sebagai cadangan per sesi.
- [x] **Logika Keputusan `app.py` & Catatan Urutan Kelas untuk Farrell (`R9`):** Keputusan memakai `argmax` dari `predict_proba` (ambang ordinal `0.35 / 0.65` dihapus). **WAJIB bagi `app.py`:** `model.classes_` di `scikit-learn` selalu diurutkan **secara alfabetis**, yaitu **`["HEALTHY", "MAINTENANCE", "WATCH"]`** (bukan `HEALTHY, WATCH, MAINTENANCE`). Oleh karena itu, `app.py` **harus** mengambil label prediksi melalui `model.classes_[int(proba.argmax())]` dan **dilarang** mengasumsikan indeks urutan `0=HEALTHY, 1=WATCH, 2=MAINTENANCE`.
- [x] **Kontrol Aktuator MQTT:** Perintah `RESTART` & `ACK` dikirim melalui topik **`sic8/samsul/predictive/command`** saja (topik `ack` dihapus).
- [ ] **Verifikasi Saat Data Masuk:** Jalankan Audit `W4` pada CSV uji coba Farrell, samakan versi `scikit-learn` di laptop Farrell, pastikan `list(model.classes_) == ["HEALTHY", "MAINTENANCE", "WATCH"]`, dan cocokkan 5 baris `handover_5_samples_check.csv` (Uji Integrasi #4).
