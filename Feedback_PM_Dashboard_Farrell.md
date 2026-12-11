# Feedback PM untuk Dashboard Specification v3

**Untuk:** Farrell Nabil Deyandra (Software Engineer)
**Dari:** Muhammad Alif Fahmi Jati (Project Manager)
**Tanggal:** 10 Desember 2026
**Dokumen yang direview:** `DASHBOARD_SPEC.md` (diperbarui 10 Desember 2026)
**Acuan:** `Arahan_Farrell_Firmware_Dashboard.md`, PRD terbaru, laporan Stage 3

---

## 1. Ringkasan

Lapisan penjelasan LLM (Gemini) yang kamu tambahkan sudah dirancang dengan baik. Fitur ini juga memperkuat nilai proyek, karena guideline Stage 3 berjudul "SIC 8 + LLM".

Masalahnya, sebagian besar arahan **Prioritas 1 (D1 sampai D4) belum masuk**. Spesifikasi ini masih memakai skema Stage 2: `vib_rms`, `delta_pct`, ambang 0,35 dan 0,65, perintah `RUN`, dan topik `ack`. Selama skemanya belum diganti, telemetri 12 fitur dari firmware akan dihitung sebagai `bad` dan dibuang. Akibatnya **koleksi data belum bisa dimulai**.

**Status:** perlu revisi. Kerjakan Prioritas 1 di bagian 4 dulu, baru penyempurnaan LLM.

---

## 2. Yang dipertahankan

| Bagian | Alasan |
|---|---|
| LLM hanya membaca data (read-only), tanpa akses MQTT | Sesuai batasan di laporan: LLM tidak boleh mengendalikan aktuator |
| Fallback statis ketika LLM gagal | Demo tetap aman meskipun internet atau API bermasalah |
| API key hanya dari `secrets.toml`, tidak di-hardcode, tidak dikirim ke ESP32 | Sesuai aturan keamanan tim |
| `session_id`, API key, dan payload mentah tidak dikirim ke Gemini | Data yang keluar minimal |
| Prompt meminta jawaban berdasarkan data dan jujur kalau data kurang | Mencegah LLM mengarang |
| Banner model stub dan `SP_ALLOW_STUB` | Mencegah status palsu tampil seolah-olah hasil model |
| Kartu latensi, `model_version`, `data_source` | Dipakai untuk T-07 dan bukti pengujian |
| Last Will ke topik `service` (dari ESP32 dan dashboard) | Kondisi NO DATA terdeteksi dari dua sisi |
| `counts["bad"]` untuk payload yang tidak sesuai skema | Memudahkan debugging integrasi |

---

## 3. Arahan sebelumnya yang belum dikerjakan

| Kode | Arahan | Kondisi di spesifikasi |
|---|---|---|
| D1 | `schema.py` memakai 12 `FEATURES` sesuai kontrak | Masih `vib_rms, vib_ema, delta_pct, temp, hum`. Ada usulan menurunkan `vib_rms` dari rata-rata ketiga sumbu, tapi itu **tidak boleh**, karena model William dilatih dengan 12 fitur per sumbu |
| D2 | Mode koleksi yang menulis CSV berlabel dan tidak mengirim command | Belum ada |
| D3 | `RUN` diganti `RESTART` | Masih `RUN` |
| D4 | Topik `ack` dihapus; ACK dan RESTART lewat topik `command` | Masih ada topik `ack` |
| D5 | Grafik delta diganti grafik RMS | Masih grafik delta dengan garis 25 dan 55 |
| D6 | Status ditentukan dengan `argmax` | Masih memakai ambang 0,35 dan 0,65 (bagian 10) |
| D7 | Simulasi memutar ulang CSV tiap 2 detik dan diberi label SIMULASI | Masih data sintetis lokal tiap 5 detik |
| D9 | Hapus angka delta per kelas yang tidak ada sumbernya | Masih ada "HEALTHY 0.4, WATCH 33.8, MAINTENANCE 85.3" (bagian 11) |
| F1 | Nama fitur `p2p_*` dan `kurt_*` | Contoh payload masih `peak2peak_*` dan `kurtosis_*` |
| F2 | Hapus EMA, `delta_pct`, dan commissioning baseline | Masih ada `ema_*`, `delta_pct`, dan baseline per level PWM |
| F3 | Field waktu `timestamp`, tetap dikirim walaupun NTP gagal | Masih `ts`, dan dihilangkan kalau NTP belum sinkron |

---

## 4. Revisi yang diminta

### Prioritas 1: harus selesai sebelum sesi koleksi pertama

- [ ] **R1. Kerjakan D1 sampai D4 dan F1 sampai F3** (tabel di bagian 3).
  - Contoh payload di bagian 6.1 diganti menjadi kontrak resmi: `timestamp, session_id, pwm, rms_x, p2p_x, kurt_x, crest_x, ... , crest_z, temp, hum`.
  - Kalau NTP belum sinkron, kirim `millis()/1000`, jangan hilangkan field-nya. Notebook William sudah bisa menangani kasus itu lewat `received_at`.
- [ ] **R2. Terapkan keputusan baru: satu kecepatan, PWM 200.**
  - Contoh `"pwm": 180` diganti `200`.
  - Semua penyebutan baseline per level PWM (120, 180, 240) dihapus.
  - Total 18 sesi, 6 per kelas, semuanya pada PWM 200.
- [ ] **R3. Mode koleksi (D2).**
  - Kolom CSV: `timestamp, received_at, session_id, pwm, 12 fitur, temp, hum, label`.
  - Dalam mode ini dashboard tidak mengirim command apa pun, termasuk status.
  - Target uji: satu sesi 60 detik menghasilkan sekitar 30 baris dengan nama kolom yang lolos audit W4 di notebook William.

### Prioritas 2: sebelum demo dan pengambilan video

- [ ] **R4. Ganti model dan SDK Gemini.**
  - `gemini-1.5-flash-latest` sudah dipensiunkan Google, sehingga request akan gagal (error 404) dan dashboard selalu jatuh ke fallback statis.
  - Paket `google-generativeai` juga sudah deprecated. Pindah ke SDK `google-genai`.
  - Pakai model Flash yang masih didukung, dan cek namanya di daftar model resmi Gemini API sebelum dipakai.
  - Tulis nama model final di spesifikasi. Laporan akan mengutipnya.
- [ ] **R5. Jangan panggil Gemini setiap kali dashboard refresh.**
  - Konteks berisi probabilitas 4 desimal dan ringkasan 10 data terakhir, dan keduanya berubah tiap 2 detik. Akibatnya cache hampir tidak pernah terpakai, dan API dipanggil terus selama expander terbuka. Ini boros kuota dan bisa kena rate limit saat demo.
  - Usulan: penjelasan dibuat hanya saat tombol **"Jelaskan kondisi sekarang"** ditekan, atau saat status berubah, misalnya dari HEALTHY ke WATCH.
  - Toggle AI sebaiknya default **mati**.
- [ ] **R6. Perbarui isi konteks LLM.**
  - `vib_rms` dan `delta_pct` diganti `rms_x`, `rms_y`, `rms_z` dan dua atau tiga fitur lain yang paling penting menurut feature importance dari William.
  - Tambahkan apakah motor sedang terkunci, supaya penjelasan saat MAINTENANCE sesuai keadaan sebenarnya.
- [ ] **R7. Perbaiki catatan di sidebar.**
  - Tulisan sekarang: "Status MAINTENANCE dan LED merah tetap sampai model memprediksi pulih". Kalimat ini bertentangan dengan desain latch: setelah MAINTENANCE, motor berhenti, telemetri berhenti (F9), dan prediksi baru diabaikan.
  - Ganti menjadi: "MAINTENANCE mengunci motor. ACK membisukan buzzer. RESTART atau menahan tombol 2 detik melepas kunci dan masuk probation 10 detik."
- [ ] **R8. Batasi input API key di sidebar untuk development saja.**
  - Saat demo dan perekaman video, key wajib dari `secrets.toml`, supaya kolom key tidak pernah tampil di layar.
  - Tambahkan `secrets.toml` ke `.gitignore`, kalau belum.
- [ ] **R9. Pisahkan data simulasi dari log bukti.**
  - Baris simulasi sekarang ikut tertulis ke `logs/feedback.csv`. Tulis ke file terpisah, misalnya `logs/simulasi.csv`, atau beri tanda `data_source = SIMULASI` di setiap barisnya.
  - Notebook William menolak data bertanda sintetis, jadi data simulasi tidak boleh tercampur ke CSV koleksi.
- [ ] **R10. Tambahkan 12 fitur ke `feedback.csv`.** Dengan begitu log saat pengujian bisa dipakai untuk analisis dan retraining.

### Prioritas 3: perapian dokumen

- [ ] **R11. Topik `status` dibuat opsional.** Topik ini tidak ada di kontrak. Boleh dipertahankan untuk pemantau lain, tapi tulis bahwa firmware tidak subscribe ke topik ini.
- [ ] **R12. Jelaskan reaksi firmware saat dashboard mati**, yaitu saat menerima LWT `src: "dashboard"`. Usulan PM: LCD menampilkan "NO DASHBOARD", motor tetap berjalan sesuai F4, dan status terakhir tidak dipakai lagi.
- [ ] **R13. Tulis bahwa `app.py` mengambil label lewat `model.classes_[argmax]`.** Urutan kelas di model William alfabetis (`HEALTHY, MAINTENANCE, WATCH`), jadi jangan menganggap urutannya HEALTHY, WATCH, MAINTENANCE.
- [ ] **R14. Ganti acuan "PRD revisi v0.2" menjadi PRD terbaru.** PRD sekarang sudah memuat PWM 200, beban koin, dan 18 sesi.

---

## 5. Yang dikirim balik ke PM

1. `DASHBOARD_SPEC.md` versi revisi.
2. CSV dari satu sesi uji coba 60 detik dalam mode koleksi, untuk diaudit William (W4).
3. Tangkapan layar dashboard yang sedang menampilkan 12 fitur dari ESP32 asli, bukan data simulasi.
4. Nama model Gemini final dan satu contoh penjelasan asli dari dashboard, untuk lampiran laporan.
