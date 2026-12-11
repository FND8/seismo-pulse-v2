# Handoff Konteks — SeismoPulse v2 (`seismo-pulse-v2`)

Lanjutkan pengerjaan implementasi feedback PM (Alif, 11 Des 2026, commit `cee7582`) di workspace baru `C:\Users\denny\seismo-pulse-v2` (sebelumnya `c:\Users\denny\samsul`).

## Status Terakhir

### Sudah Selesai (Belum Diverifikasi Test)
- **Stage 1 (B1 & B2 — Blocker Koleksi Data)** di `app.py`:
  - `Feed.set_collection(self, aktif, label, session_id=None)` dan `Feed._append_collection()` sudah diupdate untuk meng-override `session_id` dari firmware (`s01`) dengan input user.
  - `live_panel()` sudah diupdate untuk auto-stop timer koleksi 60 detik (`_collect_until`) dan mencatat jumlah baris.
  - Kontrol **Koleksi Data** (toggle aktif/nonaktif, selectbox label `HEALTHY`/`WATCH`/`MAINTENANCE`, input `session_id`, tombol timer 60s) sudah ditambahkan di `with st.sidebar:` di atas `_render_ai_assistant()`.

### Belum Dikerjakan (Next Steps)
1. **Verifikasi Stage 1**:
   - Jalankan `.\.venv\Scripts\python.exe test_streamlit_smoke.py` (dan `test_llm_stress.py` jika perlu) di `C:\Users\denny\seismo-pulse-v2`.
2. **Stage 2 (K2 & K3 — Firmware & Keamanan Topik MQTT)**:
   - Ubah `PWM_FREQ` dari `5000` ke `1000` Hz di firmware `.ino`.
   - Sembunyikan prefix topik MQTT menggunakan `TOPIC_PREFIX` di `secrets.h` / `secrets.example.h` (firmware) dan `MQTT_TOPIC_PREFIX` / `SP_TOPIC_PREFIX` di `.streamlit/secrets.toml` / `schema.py` / `app.py`.
3. **Stage 3 (Perbaikan Lain 1–7)**:
   - Perbaiki fallback `data_source` di `schema.py` (`load_or_stub`) menjadi `"UNKNOWN"` (bukan `REAL_SENSOR`).
   - Kembalikan panel status rule-based (`_penjelasan_statis()`) di bawah kartu status di `app.py`.
   - Hilangkan `UserWarning` scikit-learn dengan mengirim `pd.DataFrame([vec], columns=schema.FEATURES)` ke `predict_proba()`.
   - Cek kembali toggle/mode simulasi (FR-6).
   - Update `Serah_Terima_PM_Dashboard_v3.md` dan `README.md`.
   - Bersihkan file sisa: `ml/model.pkl`, `model.stage2-5fitur.pkl.bak`, dan `secrets.toml.example`.

## Catatan Lingkungan
- Jika `.\.venv\Scripts\streamlit.exe` error launcher karena path lama `samsul`, jalankan via `.\.venv\Scripts\python.exe -m streamlit run app.py` atau buat ulang `.venv`.
