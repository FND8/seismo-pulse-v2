# Serah Terima ke PM — Dashboard SeismoPulse v3 (Bagian 5)

**Untuk:** Muhammad Alif Fahmi Jati (Project Manager)  
**Dari:** Farrell Nabil Deyandra (Software Engineer)  
**Tanggal:** 10 Desember 2026  
**Acuan:** `Feedback_PM_Dashboard_Farrell.md` (Bagian 5: Yang dikirim balik ke PM)

---

## Checklist Kelengkapan Pengiriman

| No | Item | Status | Keterangan |
|---|---|---|---|
| 1 | `DASHBOARD_SPEC.md` versi revisi | ✅ Siap | Sudah diperbarui sesuai seluruh poin revisi R1–R14. |
| 2 | CSV sesi uji coba 60 detik (mode koleksi) | ✅ Siap | `data/koleksi_20261210.csv` (30 baris, label `WATCH`, 12 fitur sesuai kontrak W4). |
| 3 | Tangkapan layar dashboard 12 fitur dari ESP32 asli | ⏳ Lampirkan | Ambil saat ESP32 menyala, **Mode simulasi mati**, dan `SP_MODEL=ml/model.joblib`. |
| 4 | Nama model Gemini final + contoh penjelasan asli | ⏳ Lampirkan | Model: `gemini-3.8-flash` (atau `gemini-3.5-flash-lite`); salin output dari expander AI di dashboard. |

---

## Panduan Pengambilan Bukti #3 dan #4

1. Nyalakan ESP32 dan pastikan terhubung ke broker MQTT (`broker.hivemq.com:1883`).
2. Jalankan dashboard menggunakan model terlatih:
   ```powershell
   $env:SP_MODEL = "ml/model.joblib"
   .venv\Scripts\python.exe -m streamlit run app.py
   ```
   *(Opsional, jika `gemini-3.8-flash` sedang sibuk/`503`, tambahkan `$env:SP_GEMINI_MODEL = "gemini-3.5-flash-lite"` sebelum menjalankan Streamlit.)*
3. Pastikan toggle **Mode simulasi (tanpa MQTT)** dalam keadaan **mati**, lalu tunggu telemetri dari ESP32 masuk.
4. Ambil *screenshot* halaman utama dashboard dan tabel 10 data terakhir (pastikan caption atas menampilkan `model Decision Tree` dan bukan `STUB-0.0`).
5. Aktifkan toggle **Aktifkan penjelasan AI**, buka expander **Penjelasan AI (Gemini) - hasil prediksi**, klik **Jelaskan kondisi sekarang**, lalu salin hasilnya ke bagian lampiran di bawah.

---

## Draf Pesan Siap Kirim ke PM

> **Laporan Progres Dashboard v3 (Bagian 5 — Tindak Lanjut Feedback PM)**
> 1. `DASHBOARD_SPEC.md` versi revisi sudah diperbarui sesuai seluruh poin R1–R14.
> 2. Terlampir CSV sesi koleksi 60 detik (`data/koleksi_20261210.csv`, 30 baris, 12 fitur sesuai kontrak W4).
> 3. Terlampir tangkapan layar dashboard yang menampilkan telemetri 12 fitur langsung dari ESP32 asli beserta prediksi model `Decision Tree` (`ml/model.joblib`).
> 4. Model Gemini yang digunakan: `gemini-3.8-flash` *(atau `gemini-3.5-flash-lite`)*, beserta contoh output penjelasan asli dari dashboard terlampir.

---

## Lampiran (Isi Sebelum Dikirim)

- **Screenshot Dashboard (ESP32 Live):** `[tempelkan gambar di sini]`
- **Nama Model Gemini Final:** `gemini-3.8-flash` *(ubah jika memakai `gemini-3.5-flash-lite`)*
- **Contoh Output Penjelasan Gemini:**
  ```text
  [salin teks penjelasan dari expander "Penjelasan AI (Gemini)" di sini]
  ```
