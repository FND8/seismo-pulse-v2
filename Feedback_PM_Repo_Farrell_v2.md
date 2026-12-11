# Feedback PM untuk Repo `seismo-pulse-v2`

**Untuk:** Farrell Nabil Deyandra (Software Engineer)
**Dari:** Alif (PM)
**Tanggal:** 11 Desember 2026
**Commit yang dicek:** `cee7582` (Initial commit)
**Status:** Kemajuan besar, tetapi ada 2 hal yang masih menghalangi koleksi data

---

## Yang sudah dicek dan hasilnya

PM meng-clone repo lalu menjalankan bagian yang bisa diuji tanpa hardware:

| Uji | Hasil |
|---|---|
| `pytest tests/test_llm_context.py` | 4 lulus |
| `test_streamlit_smoke.py` (tanpa API key dan broker) | Lulus, dashboard dan "Asisten Analisis (AI)" tampil |
| Jalur inference memakai `model.joblib` dari notebook William | Benar. `classes_` alfabetis terbaca dengan benar, dan HEALTHY, WATCH, MAINTENANCE masing-masing diprediksi sesuai kelasnya |
| CSV dari fungsi koleksi dibaca notebook William | Lulus audit W4 tanpa `COLUMN_MAPPING`, W3 tanpa cadangan, `pwm` 200 di semua baris, notebook jalan sampai `model.joblib` |
| Cari API key atau password di repo | Tidak ditemukan. `secrets.toml` dan `secrets.h` sudah masuk `.gitignore` |
| Tes host firmware (`run_tests.py`) | Tidak dijalankan karena laptop PM tidak punya compiler C++ |

## Yang sudah baik (pertahankan)

- Skema 12 fitur, topik `ack` dihapus, `RESTART` resmi, `RUN` tinggal alias.
- `argmax_status` memakai `model.classes_`, jadi probabilitas tidak tertukar.
- Firmware: kurtosis Pearson dihitung benar, motor langsung jalan PWM 200 saat boot, satu frame `locked:true` lalu telemetri berhenti, firmware bereaksi ke LWT dashboard ("NO DASHBOARD", motor tetap jalan), dan watchdog tidak menebak status.
- Chatbot sesuai prompt:
  - tiga modul `llm_*` terpisah dari MQTT
  - SDK `google-genai`, `system_instruction`, suhu 0.2
  - batas 30 pertanyaan dan jeda 3 detik
  - log `llm_chat.csv`
  - fallback saat offline
- Log simulasi dipisah dari `feedback.csv`.
- Banner STUB dan penolakan model yang fiturnya tidak cocok.

---

## Penghalang koleksi data (kerjakan dulu)

### B1. Mode koleksi tidak bisa dinyalakan dari dashboard

Di `app.py`, `live_panel()` menulis `collection_mode = False` secara tetap, dan `feed.set_collection()` tidak dipanggil di mana pun. Di sidebar juga tidak ada toggle atau pilihan label. Akibatnya file `data/koleksi_*.csv` tidak akan pernah terbentuk dari dashboard.

Fungsi penulisnya sendiri sudah benar. PM sudah mengujinya dengan memanggil `set_collection()` langsung dari skrip, dan hasilnya terbaca bersih oleh notebook William. Yang kurang hanya kontrol di UI. Tambahkan di sidebar, di atas chatbot:

- Toggle **Mode koleksi**.
- Pilihan label: HEALTHY, WATCH, MAINTENANCE.
- Kolom isian **session_id**. Lihat B2.
- Tombol **Mulai sesi 60 detik** yang otomatis berhenti setelah 60 detik dan menampilkan jumlah baris yang tertulis.

Nilai toggle dan label harus diteruskan ke `feed.set_collection(aktif, label)` dan ke `live_panel()`.

### B2. `session_id` selalu `s01`

Firmware memakai `SESSION_ID "s01"` dan hanya bisa diganti lewat perintah serial `S H02` dari laptop yang tersambung USB. Kalau lupa diganti, ke-18 sesi akan tercatat sebagai satu sesi. Pembagian fold per sesi di notebook William jadi rusak, dan cek W1 (minimal 5 sesi per kelas) gagal.

Solusi paling sederhana tanpa mengubah firmware: dashboard menulis `session_id` dari kolom isian B1 ke CSV koleksi, menggantikan nilai dari payload. Format yang disepakati: `H01`–`H06`, `W01`–`W06`, `M01`–`M06`. ID yang sama dipakai di `sesi_rpm.csv`.

---

## Perlu keputusan sebelum koleksi

### K1. Laju sampling dan filter MPU6050

Firmware sekarang memakai 200 Hz, jendela 2 detik (400 sampel), dan filter low-pass internal (DLPF) 44 Hz. Laporan dan PRD masih menulis 256 sampel pada sekitar 500 Hz.

Selain soal dokumen yang tidak sama, ada risiko teknis. Ketidakseimbangan bilah muncul pada frekuensi putaran, yaitu RPM dibagi 60. Kalau motor di PWM 200 berputar di atas sekitar 2.600 RPM (44 Hz), filter 44 Hz justru meredam sinyal utama yang mau kita deteksi.

Usulan PM:

1. Ukur RPM di PWM 200 dulu. Ini memang wajib dicatat.
2. Kalau RPM/60 di atas sekitar 35 Hz, naikkan ke 500 Hz dengan DLPF 94 Hz atau lebih dan I2C 400 kHz.
3. Setelah itu PM menyamakan laporan dan PRD dengan angka final firmware.

Keputusan ini harus diambil sebelum sesi pertama. Mengubahnya setelah koleksi berarti semua data harus direkam ulang.

### K2. Frekuensi PWM motor

Firmware memakai `PWM_FREQ 5000`, padahal yang dikunci di arahan, laporan, dan PRD adalah 1000 Hz (`ledcAttach(ENA, 1000, 8)`). Ganti ke 1000 Hz, karena L298N lebih stabil di frekuensi rendah. Atau beri tahu PM kalau 5000 Hz sudah diuji lebih baik.

### K3. Broker publik: sembunyikan prefiks topik (sudah diputuskan)

**Keputusan PM: tetap memakai broker publik `broker.hivemq.com:1883`.** Broker ini tidak memakai login. Repo kita juga publik dan sekarang mencantumkan nama topik `sic8/samsul/predictive/...`. Artinya siapa pun yang membaca repo bisa mengirim `{"status":"MAINTENANCE"}` atau `RESTART` ke perangkat kita saat demo.

Yang perlu dikerjakan:

1. Ganti bagian `sic8/samsul/predictive` di semua topik dengan prefiks acak yang tidak ditulis di repo, misalnya `sp-7f3k9q`:
   - Firmware: definisikan `TOPIC_PREFIX` di `secrets.h`, lalu bentuk ketiga topik dari prefiks itu.
   - Dashboard: baca `MQTT_TOPIC_PREFIX` dari `secrets.toml`, dengan cadangan env `SP_TOPIC_PREFIX`.
   - Di `secrets.example.h` dan `secrets.toml.example`, isi dengan contoh palsu saja.
2. Prefiks asli hanya dibagikan lewat chat tim, tidak ditulis di laporan, PRD, atau repo.
3. Nama topik lama tetap tercatat di riwayat Git. Karena itu prefiks baru harus berbeda total dari `sic8/samsul/predictive`.
4. Pastikan firmware menolak perintah dengan `v` yang bukan `1`, dan dashboard tetap menolak payload yang tidak lolos `validate_telemetry`.

Prefiks yang tersembunyi tidak membuat sistem aman sepenuhnya. Langkah ini hanya mencegah orang yang sekadar membaca repo mengganggu demo, dan itu cukup untuk Stage 3. Risikonya akan PM catat di bagian batasan laporan.

---

## Perbaikan lain (setelah B1 dan B2)

1. **Label sumber data menyesatkan.** `load_or_stub` memberi label `REAL_SENSOR (N baris)` ke semua model yang punya `dataset_rows`. Saat diuji dengan model dari data buatan, dashboard tetap menulis REAL_SENSOR.
   - Pakai nilai `data_source` dari artefak kalau ada. Kalau tidak ada, tampilkan `UNKNOWN`.
   - PM akan minta William menambahkan `data_source` ke `model.joblib`.
   - `ml/model.joblib` yang sekarang ada di repo bukan hasil data asli. Hapus dari repo atau beri nama yang jelas.
2. **Panel status rule-based belum tampil.** Rancangannya dua bagian: panel penjelasan status singkat tanpa LLM, ditambah chatbot. `_penjelasan_statis()` sudah ada tetapi tidak dipanggil. Tampilkan di bawah kartu status. Fungsi lama `generate_explanation`, `_buat_prompt`, dan `_konteks_llm` sudah tidak dipakai, jadi hapus saja.
3. **Peringatan scikit-learn setiap pesan.** Model dilatih dengan nama kolom, sedangkan `feature_vector()` mengirim array biasa. Akibatnya muncul `UserWarning` setiap 2 detik. Kirim `pd.DataFrame(..., columns=schema.FEATURES)`.
4. **Mode simulasi (FR-6)** sekarang dikunci `SIM_MODE = False` tanpa toggle. Kalau FR-6 masih ada di PRD, kembalikan toggle-nya.
5. **`Serah_Terima_PM_Dashboard_v3.md` sudah tidak sesuai dengan kode.** Dokumen itu masih menyebut toggle simulasi, toggle "Aktifkan penjelasan AI", dan expander penjelasan Gemini. Perbarui setelah B1 selesai.
6. **CSV uji 60 detik** (`koleksi_20261210.csv`) tidak ada di repo karena di-ignore, dan itu sudah benar. Kirim langsung ke PM dan William.
7. **Kerapian repo:**
   - Hapus `ml/model.pkl` dan `model.stage2-5fitur.pkl.bak`.
   - Isi `README.md` dengan cara menjalankan dashboard dan firmware.
   - Pastikan nama model Gemini di `secrets.toml.example` ada di daftar model resmi.
8. **`build_knowledge.py`** belum ada. Ini dikerjakan setelah data asli terkumpul, sesuai prompt LLM.

---

## Urutan kerja

1. B1 dan B2 (mode koleksi dan `session_id`).
2. Ukur RPM di PWM 200 dan kabari PM untuk keputusan K1. Kerjakan K2 sekalian.
3. Rekam 1 sesi uji 60 detik dengan alur baru, lalu kirim CSV-nya ke William.
4. K3: prefiks topik dari `secrets`. Kerjakan sebelum latihan demo.
5. Perbaikan lain 1–8.
