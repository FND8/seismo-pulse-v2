# Arahan Kerja: Firmware ESP32 dan Dashboard

**Untuk:** Farrell Nabil Deyandra (Software Engineer)
**Dari:** Alif (Project Manager)
**Tanggal:** 10 Desember 2026
**Acuan:** Laporan Stage 3, PRD SeismoPulse Stage 3 Draft v0.2, Panduan integrasi SeismoPulse

---

## Ringkasan

Terima kasih untuk `Firmware ESP32.md` dan `DASHBOARD_SPEC.md`. Pin, state machine, probation 10 detik, watchdog, dan Last Will sudah bagus dan dipertahankan. Masih ada beberapa bagian yang belum sesuai laporan, terutama sisa logika Stage 2 dan nama fitur. Akibatnya, **koleksi data belum bisa dimulai**. Tolong kerjakan arahan di bawah sesuai urutan prioritas.

**Tenggat:** `[isi tanggal]`. Prioritas 1 harus selesai sebelum sesi koleksi pertama.

---

## Keputusan yang sudah dikunci

| Hal | Keputusan |
|---|---|
| Nama 12 fitur | `rms_x, p2p_x, kurt_x, crest_x, rms_y, p2p_y, kurt_y, crest_y, rms_z, p2p_z, kurt_z, crest_z` (urutan ini juga) |
| Field waktu | `timestamp` |
| Perintah lepas kunci | `RESTART` (bukan `RUN`) |
| Perintah bisukan buzzer | `ACK` |
| Topik MQTT | `.../telemetry`, `.../command`, `.../service` (Last Will). Topik `.../ack` dihapus. |
| Logika keputusan di dashboard | `argmax` dari `predict_proba`, sama dengan evaluasi William |
| Fitur Stage 2 | EMA, `delta_pct`, dan commissioning baseline dihapus |
| Konvensi kurtosis | Pearson, tanpa dikurangi 3 (derau acak sekitar 3,0; sinus murni sekitar 1,5) |
| Probation 10 detik | Dipertahankan |

**Masih terbuka:** broker yang dipakai, HiveMQ Cloud (TLS, port 8883, akun sendiri) atau broker publik (port 1883). Tolong kirim pilihanmu dan alasannya. Usulan PM: HiveMQ Cloud, karena command bisa mematikan motor.

---

## Prioritas 1: wajib sebelum koleksi data

### Firmware

- [ ] **F1. Ganti nama key fitur** di JSON telemetry: `peak2peak_*` menjadi `p2p_*`, dan `kurtosis_*` menjadi `kurt_*`. Hanya 6 key yang berubah.
- [ ] **F2. Hapus fitur Stage 2:** `ema_x/y/z`, `delta_pct`, commissioning baseline, `Preferences` namespace `sp3`, dan konstanta `BASE_PWM_*`.
- [ ] **F3. Ganti `ts` menjadi `timestamp`.** Kalau NTP belum sinkron, tetap kirim `millis()/1000` supaya baris tidak kosong.
- [ ] **F4. Motor tetap jalan sebelum ada status.** Saat mode koleksi, dashboard tidak mengirim command. Jadi pada kondisi "belum ada command", motor harus berputar di PWM yang diatur, dengan LED merah kedip lambat. Watchdog 10 detik cukup menampilkan "NO DATA" di LCD tanpa mematikan motor.
- [ ] **F5. Perintah Serial untuk sesi koleksi**, supaya tidak perlu upload ulang di setiap sesi:
  - `S H02` mengganti `session_id`
  - `P 200` mengganti PWM (0 sampai 255) dan langsung menerapkannya ke motor
  - balas konfirmasi ke Serial, misalnya `session_id = H02`
- [ ] **F6. Laporkan laju sampling sebenarnya.** Laporan menulis 256 sampel pada ±500 Hz, sedangkan spesifikasimu menulis `samples: 398`. Kirim jumlah sampel per jendela dan laju samplingnya (Hz). Kalau implementasimu lebih baik, laporan yang akan disesuaikan.
- [ ] **F7. Hitung kurtosis dengan konvensi Pearson**, lalu tulis rumusnya di komentar kode.

### Dashboard

- [ ] **D1. Ganti skema telemetry** dari `vib_rms`, `vib_ema`, `delta_pct` ke 12 `FEATURES`. Simpan `FEATURES` di satu file `schema.py` yang dipakai di seluruh `app.py`.
- [ ] **D2. Tambah mode koleksi data berlabel:**
  - toggle "Mode koleksi data" dan pilihan label `HEALTHY` / `WATCH` / `MAINTENANCE` di sidebar
  - setiap pesan telemetry ditulis ke `data/koleksi_YYYYMMDD.csv` dengan kolom: `timestamp, received_at, session_id, pwm, 12 fitur, temp, hum, label`
  - `received_at` adalah waktu terima di laptop, sebagai cadangan kalau `timestamp` ESP32 bermasalah
  - selama mode koleksi aktif, **tidak ada command yang dikirim** ke ESP32 dan tidak ada prediksi
- [ ] **D3. Ganti `RUN` menjadi `RESTART`** di tombol dan payload command. Label tombol: "Restart motor".
- [ ] **D4. Hapus topik `ack`.** ACK cukup dikirim sebagai `{"cmd":"ACK"}` di topik command.

**Selesai kalau:** satu sesi uji coba 2 menit menghasilkan CSV dengan 12 fitur bernama benar, `session_id` sesuai yang diketik di Serial, dan motor tetap berputar selama sesi.

---

## Prioritas 2: sebelum uji integrasi

### Firmware

- [ ] **F8. Turunkan clock I2C ke 100 kHz.** Ekspander PCF8574 di modul LCD dirancang untuk 100 kHz, dan pull-up LCD sudah dilepas.
- [ ] **F9. Telemetry berhenti selama terkunci.** Setelah MAINTENANCE, ESP32 tidak mengirim telemetry sampai tombol ditahan 2 detik atau `RESTART` diterima. Telemetry lanjut lagi selama probation.
- [ ] **F10. Subscribe command dengan QoS 1** (`mqtt.subscribe(topic, 1)`). PubSubClient mendukung subscribe QoS 1; yang terbatas QoS 0 hanya publish.

### Dashboard

- [ ] **D5. Hapus kartu dan grafik delta %** beserta garis 25 dan 55. Ganti dengan grafik RMS X/Y/Z yang diwarnai menurut label prediksi, sesuai laporan.
- [ ] **D6. Pakai `argmax`** untuk menentukan status. Hapus ambang ordinal 0,35 / 0,65. Ambang hanya dipakai lagi kalau William menurunkannya dari hasil cross-validation.
- [ ] **D7. Mode simulasi memutar ulang CSV koleksi** setiap 2 detik dengan label "SIMULASI" yang jelas. Mode ini tidak boleh membuat data acak dan harus bisa jalan tanpa MQTT.
- [ ] **D8. Status NO DATA dari topik `service`** (Last Will) tampil di dashboard.
- [ ] **D9. Hapus angka "Delta per kelas: 0,4 / 33,8 / 85,3"** dari spesifikasi. Angka ini belum berasal dari data Stage 3.
- [ ] **D10. Muat `model.joblib`** dengan `assert bundle["features"] == FEATURES`, lalu samakan versi scikit-learn di `requirements.txt` dengan versi dari William.

**Pertahankan:** kartu status, confidence, suhu, dan latensi; tombol ACK, Restart, dan unduh CSV; `feedback.csv`; field `model_version` dan `data_source`; peringatan "MODEL STUB"; tabel 10 prediksi terakhir dengan `p_healthy`, `p_watch`, `p_maint`.

---

## Prioritas 3: kerapian spesifikasi

- [ ] Hapus "pull-up 10 kΩ ke 3V3" pada DHT22. Modul DHT22 sudah punya pull-up sendiri.
- [ ] Perbaiki pernyataan "1 file .ino tanpa file terpisah", karena spesifikasi masih merujuk `config.h` dan `features.h`.
- [ ] Ganti judul "Konsumsi Daya" menjadi "Pemakaian Memori".
- [ ] Perbaiki salah ketik: Arsitekutan, Getaram, NVES, KOMPISI, pesam, BUKA (seharusnya BUKAN), GRFIK.

---

## Yang perlu dikirim balik ke PM

1. Contoh **satu pesan telemetry asli** dari ESP32 (salin dari Serial Monitor), setelah F1 sampai F3 selesai.
2. Jawaban F6: jumlah sampel per jendela dan laju sampling (Hz).
3. Pilihan broker beserta alasannya.
4. CSV dari satu sesi uji coba mode koleksi, untuk dicek William dengan notebook.
5. Spesifikasi firmware dan dashboard versi baru.

Kredensial WiFi dan broker jangan dimasukkan ke kode yang di-commit atau ke dokumen. Simpan di `secrets.h` dan `.streamlit/secrets.toml`, keduanya masuk `.gitignore`.
