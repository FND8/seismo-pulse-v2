# Dashboard Specification - SeismoPulse v3

**Diperbarui:** 10 Desember 2026
**Cakupan:** `app.py` (Streamlit, satu proses: service inference FR-5 + dashboard FR-6/7/8 + lapisan penjelasan LLM), `schema.py`, notebook Colab, dan kontrak MQTT dengan firmware ESP32.

Dokumen ini sudah diselaraskan dengan feedback PM (R1–R14): 12 fitur getaran, `timestamp` selalu dikirim, keputusan `argmax`, PWM 200 / 18 sesi, mode koleksi, `RESTART` menggantikan `RUN`, dan topik `ack` dihapus.

---

## 1. Ringkasan

Dashboard adalah satu proses Streamlit yang:

1. Berlangganan telemetri dari ESP32 lewat MQTT.
2. Menjalankan model (atau stub) untuk menghasilkan `status` + `confidence`.
3. Mengirim keputusan kembali ke ESP32 lewat topik `command`.
4. Dapat masuk **mode koleksi**: menulis CSV berlabel tanpa prediksi dan tanpa command.
5. Menampilkan metrik, grafik RMS X/Y/Z, tabel 12 fitur, dan tombol aksi manual.
6. Menampilkan **penjelasan bahasa Indonesia** dari Gemini berdasarkan data dashboard (on-demand).

LLM bersifat **read-only**: hanya menjelaskan hasil prediksi, tidak pernah mengirim perintah ke ESP32, motor, buzzer, atau restart.

---

## 2. UI Layout

Urutan render dari atas ke bawah:

1. **Judul** `SeismoPulse v3 - Deteksi Dini Kerusakan Mesin`
2. **Caption** berisi `broker:port | model <versi> | data <sumber> | 12 fitur`
3. **Banner model**:
   - Artefak tidak cocok kontrak 12 fitur → error, status/confidence disembunyikan.
   - `SP_ALLOW_STUB=0` dan model stub → error "MODEL BELUM TERSEDIA".
   - Stub diizinkan → warning "MODEL STUB (STUB-0.0). Status dan confidence TIDAK bermakna".
4. **5 kartu metrik**: Status, Confidence, RMS X, Suhu, Latensi.
5. **2 grafik** berdampingan:
   - Kiri: RMS X/Y/Z (g) + titik berwarna status prediksi. **Tidak ada garis ambang.**
   - Kanan: probabilitas tiap kelas (0–1) **tanpa garis ambang**, atau suhu/kelembapan bila prediksi disembunyikan.
6. **Tabel 10 data terakhir**:
   - Dengan model: `ts, status, confidence, p_healthy, p_watch, p_maint, 12 fitur, temp, hum`.
   - Tanpa model / mode koleksi: `ts, session_id, pwm, 12 fitur, temp, hum, label`.
7. **3 tombol aksi**: ACK, Restart motor, Unduh log CSV.
8. **Expander "Penjelasan AI (Gemini) - hasil prediksi"** (lihat Bagian 4).

Sidebar (kiri) berisi kontrol, AI, dan diagnostik (Bagian 3).

---

## 3. Sidebar

| Bagian | Kontrol | Perilaku |
|--------|---------|----------|
| **Kontrol** | Toggle `Mode koleksi data` | Menulis telemetry ke `data/koleksi_YYYYMMDD.csv`. **Tidak** memanggil model, **tidak** mem-publish command/status. |
| | Selectbox `Label koleksi` | `HEALTHY` / `WATCH` / `MAINTENANCE`; hanya aktif saat mode koleksi. |
| | Toggle `Mode simulasi (tanpa MQTT)` | Bila tidak ada telemetry MQTT > 5 detik, putar ulang CSV koleksi terbaru tiap 2 detik. Ditulis ke `logs/simulasi.csv`, **tidak pernah** ke `feedback.csv`. |
| **AI Penjelasan (Gemini)** | Input `API key Gemini` (password) | Hanya muncul bila `SP_ALLOW_KEY_INPUT=1` (development). Saat demo key wajib dari `.streamlit/secrets.toml`. |
| | Toggle `Aktifkan penjelasan AI` | Default **mati**; disabled bila tidak ada key. Help text menegaskan LLM hanya membaca data. |
| **Diagnostik** | Broker, Model, Data, jumlah fitur, status MQTT | Nilai dari environment + artefak model. |
| **Catatan** | Caption aktuator | "MAINTENANCE mengunci motor. ACK membisukan buzzer. RESTART atau menahan tombol 2 detik melepas kunci dan masuk probation 10 detik." |

---

## 4. Lapisan Penjelasan AI (Gemini)

### 4.1 Konfigurasi

| Konstanta | Nilai | Arti |
|-----------|-------|------|
| `GEMINI_MODEL` | `SP_GEMINI_MODEL`, default `gemini-3.8-flash` | Model Gemini. **Nama final menunggu konfirmasi PM**; jangan di-hardcode di prompt. |
| `SP_GEMINI_TIMEOUT` | `12` | Timeout request ke API (detik). |
| `SP_GEMINI_CACHE_TTL` | `300` | Umur cache penjelasan (detik). |
| `GEMINI_API_KEY` | `.streamlit/secrets.toml` | Kunci produksi; tidak pernah ditulis di `app.py`. |
| `SP_ALLOW_KEY_INPUT` | `0` (default) | `1` hanya untuk development agar kolom key muncul di sidebar. |

Paket Python: **`google-genai`** (SDK lama `google-generativeai` sudah deprecated). Import dibungkus `try/except`; bila paket tidak terpasang, dashboard tetap jalan dengan fallback statis.

### 4.2 Sumber API key (berurutan)

1. `st.secrets["GEMINI_API_KEY"]` (produksi/demo).
2. Input sidebar `gemini_api_key_input` (hanya bila `SP_ALLOW_KEY_INPUT=1`).

Key **tidak pernah** ditulis hardcode di `app.py` dan tidak dikirim ke ESP32.

### 4.3 Alur (on-demand, default mati)

1. Expander hanya dirender bila: toggle AI aktif **dan** sudah ada data **dan** status model ditampilkan **dan** tidak sedang mode koleksi.
2. `_konteks_llm(last, rows, model_version)` menyusun konteks ringkas:
   - status, confidence (persen, 1 desimal), probabilitas tiap kelas (2 desimal),
   - `rms_x/y/z`, `rms_max`, `kurt_max`, `crest_max`,
   - `temp`, `hum`, `locked`, `mode`,
   - `ts` dipotong sampai menit (menstabilkan cache),
   - `model_version`, ringkasan status 10 data terakhir.
3. Konteks di-`json.dumps` lalu dikirim ke `generate_explanation(ctx_json)`.
4. `@st.cache_data(ttl=300)` menyimpan hasil per konteks; konteks dibulatkan agar tidak invalidasi setiap 2 detik.
5. Panggilan API hanya terjadi saat tombol **"Jelaskan kondisi sekarang"** ditekan **atau** status berubah. Tidak ada polling LLM.
6. Tombol **Hapus cache AI** membersihkan cache + teks tersimpan.

### 4.4 Isi prompt (ringkas)

Prompt meminta jawaban bahasa Indonesia yang mudah dimengerti, berisi:

1. Arti status + keyakinan model.
2. Apakah mesin sehat / waspada / perlu perawatan, dan mengapa.
3. Satu rekomendasi sederhana (saran, bukan keputusan paksa).
4. Kejujuran bila data belum cukup.

Batasan eksplisit di prompt: **jawab hanya dari data**, **jangan mengirim perintah** ke ESP32/motor/buzzer/restart, LLM hanya penjelas.

### 4.5 Fallback statis

Bila LLM tidak tersedia, key kosong, timeout, error API, atau respons kosong, `generate_explanation` mengembalikan `None` dan dashboard menampilkan `_penjelasan_statis(ctx)`:

- Header: `**(Penjelasan offline — LLM tidak tersedia)**`.
- Teks berbeda untuk MAINTENANCE / WATCH / HEALTHY.
- Kalimat tambahan berdasarkan confidence (<40%, 40–70%, ≥70%).
- Satu saran tindakan dan catatan bahwa ini bukan analisis LLM.

### 4.6 Batasan keamanan

- LLM tidak memiliki akses MQTT dan tidak dapat memicu ACK/RESTART.
- Tidak ada API key, payload mentah, atau riwayat panjang yang dikirim ke Gemini.
- Bila mode AI dimatikan: caption "Penjelasan AI dinonaktifkan..." (hanya jika sudah ada data).
- LLM tidak pernah diminta mengubah keputusan model; `argmax` tetap milik dashboard.

---

## 5. MQTT Topics

| Topik | Arah | QoS | Isi |
|-------|------|-----|-----|
| `sic8/samsul/predictive/telemetry` | ESP32 → dashboard | 0 (publish firmware) | JSON 12 fitur + `timestamp` + suhu/kelembapan. |
| `sic8/samsul/predictive/command` | dashboard → ESP32 | 1 | Status (`status`, `confidence`, `proba`, `model_version`, `data_source`, `locked`, `mode`, `ts`) **atau** perintah manual (`cmd`). |
| `sic8/samsul/predictive/status` | dashboard → observer | 0 | Salinan objek command untuk pemantau lain. |
| `sic8/samsul/predictive/service` | Last Will perangkat & dashboard | firmware QoS 0, dashboard QoS 1 | `NO_DATA` saat perangkat/proses mati mendadak. |

**Topik `ack` sudah dihapus.** ACK dan RESTART sama-sama dikirim ke `command` dengan `{"v":1,"cmd":"..."}`.

---

## 6. Kontrak JSON

### 6.1 Telemetri dari firmware (12 fitur)

`timestamp` **selalu** dikirim. Bila NTP sudah sinkron isinya epoch detik + milidetik; bila belum, `millis()/1000` (uptime detik). Dashboard hanya menghitung latensi bila nilainya > 1e9 (epoch).

```json
{
  "v": 1,
  "device": "sp-esp32-samsul",
  "session_id": "H02",
  "timestamp": 1765363200.123,
  "pwm": 200,
  "rms_x": 0.1832, "p2p_x": 0.7200, "kurt_x": 2.5100, "crest_x": 1.9200,
  "rms_y": 0.1741, "p2p_y": 0.6900, "kurt_y": 2.4700, "crest_y": 1.8800,
  "rms_z": 0.1905, "p2p_z": 0.7450, "kurt_z": 2.6000, "crest_z": 1.9500,
  "temp": 29.50,
  "hum": 61.25,
  "dht_ok": true,
  "samples": 398,
  "locked": false,
  "mode": "RUNNING"
}
```

Urutan fitur terkunci: `rms_x, p2p_x, kurt_x, crest_x, rms_y, p2p_y, kurt_y, crest_y, rms_z, p2p_z, kurt_z, crest_z`.

### 6.2 Command dari dashboard (keputusan)

```json
{
  "v": 1,
  "status": "MAINTENANCE",
  "confidence": 0.88,
  "proba": { "HEALTHY": 0.05, "WATCH": 0.07, "MAINTENANCE": 0.88 },
  "model_version": "STUB-0.0",
  "data_source": "STUB",
  "locked": true,
  "mode": "LOCKED",
  "ts": 1765363201.456
}
```

`status` ∈ `HEALTHY | WATCH | MAINTENANCE | NO_DATA`.

### 6.3 Perintah manual (lewat `command`)

```json
{ "v": 1, "cmd": "ACK" }
```

```json
{ "v": 1, "cmd": "RESTART" }
```

- **ACK** hanya membisukan buzzer; motor tetap terkunci bila `MODE_LOCKED`.
- **RESTART** melepas kunci motor dan masuk `PROBATION` 10 detik.
- Firmware masih menerima `RUN` sebagai alias lama, tetapi dashboard hanya mengirim `RESTART`.

### 6.4 Last Will (`service`)

```json
{ "v": 1, "status": "NO_DATA", "reason": "lwt", "device": "sp-esp32-samsul" }
```

Dashboard juga memasang LWT sendiri: `{"v":1,"status":"NO_DATA","src":"dashboard"}`. Firmware menampilkan `NO DASHBOARD` di LCD, tetapi **motor tetap berjalan** (kecuali sedang `LOCKED`).

---

## 7. State Machine Tampilan

- **STATUS BARIS ATAS**: status terkini + confidence. Bila prediksi disembunyikan: `NO MODEL` / `-`. Mode koleksi: `KOLEKSI`.
- **GRAFIK KIRI**: RMS X/Y/Z terhadap waktu, titik diwarnai status. Tanpa ambang.
- **GRAFIK KANAN**: probabilitas per kelas tanpa ambang; atau suhu/kelembapan saat prediksi tidak ditampilkan.
- **TABEL AKHIR**: 10 data terakhir dengan 12 fitur.
- **Mode simulasi**: memutar CSV koleksi terbaru, tidak mem-publish command, menulis `logs/simulasi.csv`.
- **Saat `locked:true`**: kartu status menampilkan kondisi kunci; telemetry dari firmware berhenti setelah satu frame terakhir (F9), sehingga dashboard mempertahankan baris terakhir.

---

## 8. Tombol Aksi

| Tombol | Fungsi | Catatan |
|--------|--------|---------|
| **ACK - bisukan buzzer** | Kirim `{"cmd":"ACK"}` ke `command` | Motor tetap terkunci bila `MODE_LOCKED`. |
| **Restart motor** | Kirim `{"cmd":"RESTART"}` ke `command` | Masuk `PROBATION` 10 detik; bila MAINTENANCE muncul lagi, kunci kembali. |
| **Unduh log CSV** | Unduh isi sesi saat ini | Kolom mengikuti baris dashboard (termasuk 12 fitur). |
| **Jelaskan kondisi sekarang** | Panggil Gemini untuk konteks terkini | Hanya teks penjelasan; tidak memengaruhi MQTT. |
| **Hapus cache AI** | Bersihkan cache penjelasan | Tidak memengaruhi data/MQTT. |

Tombol ACK/Restart **disabled** saat mode koleksi atau mode simulasi.

---

## 9. Data Logging

### 9.1 `feedback.csv` (prediksi)

- File: `logs/feedback.csv` (append; header lama otomatis diarsipkan ke `feedback.csv.bak-YYYYMMDD-HHMMSS` bila berbeda).
- Kolom: `ts, received_at, timestamp, device_ts, session_id, pwm, status, confidence, p_healthy, p_watch, p_maint, 12 fitur, temp, hum, latency_ms, model_version, data_source, source, locked, mode`.
- Hanya data MQTT (bukan simulasi).

### 9.2 `simulasi.csv`

- File: `logs/simulasi.csv`, skema sama dengan `feedback.csv`.
- Semua baris `source="simulasi"`; **tidak pernah** masuk `feedback.csv`.

### 9.3 `data/koleksi_YYYYMMDD.csv`

- Ditulis saat mode koleksi aktif.
- Kolom persis: `timestamp, received_at, session_id, pwm, 12 fitur, temp, hum, label`.
- Tidak memuat `status`/`confidence` karena model tidak dipanggil.
- Target: 18 sesi (6 per kelas) pada PWM 200, minimal 150 baris bersih.

---

## 10. Aturan Status (argmax)

- Status = kelas dengan probabilitas tertinggi: `argmax(proba)`.
- Urutan kelas **diambil dari `model.classes_`**, bukan diasumsikan dari `schema.CLASSES`. Ini mencegah probabilitas tertukar bila model William memakai urutan alfabetis (`HEALTHY, MAINTENANCE, WATCH`).
- `confidence` = probabilitas kelas terpilih.
- **Tidak ada** ambang 0.35/0.65, tidak ada EMA, tidak ada `delta_pct`.
- Bila `model.predict_proba` gagal → payload dihitung `bad`, dashboard tidak menebak.
- Model yang `feature_names`-nya ≠ 12 fitur ditolak dengan `FeatureMismatchError` dan dashboard memakai stub + banner.

---

## 11. Data Sensor & Fitur

**12 fitur getaran** per sumbu X, Y, Z:

| Fitur | Rumus firmware |
|-------|----------------|
| `rms_*` | akar dari varian (mean kuadrat komponen AC) dalam jendela 2 detik |
| `p2p_*` | `max - min` sampel mentah per sumbu |
| `kurt_*` | kurtosis Pearson `m4 / m2^2` (tanpa `-3`) |
| `crest_*` | puncak komponen AC / RMS komponen AC |

- Sampel 200 Hz, jendela 2000 ms (±400 sampel per frame).
- **Suhu & kelembapan** hanya untuk dashboard, **bukan** fitur model.
- Satu kecepatan motor: **PWM 200**. Baseline per level (120/180/240), EMA, dan `delta_pct` sudah dihapus.

---

## 12. Error Handling

| Kondisi | Perilaku |
|---------|----------|
| Payload tidak sesuai skema | `counts["bad"]` bertambah, data diabaikan. |
| `timestamp` hilang | Payload ditolak; field ini wajib. |
| Broker putus | `mqtt_state` = terputus/gagal; aktifkan **Mode simulasi**. |
| Artefak model ≠ 12 fitur | Error banner, status/confidence disembunyikan, stub dipakai. |
| Model stub + `SP_ALLOW_STUB=0` | Error banner, status/confidence & expander AI disembunyikan. |
| Model stub diizinkan | Warning "MODEL STUB"; status tetap tampil tetapi tidak bermakna. |
| API key Gemini kosong | Expander AI menampilkan info; fallback statis bila toggle aktif. |
| Paket `google-genai` tidak ada | `generate_explanation` → `None`, fallback statis. |
| Timeout/error Gemini | `None`, fallback statis + caption "LLM tidak tersedia". |
| Belum ada data | Info "Belum ada data...", expander AI tidak dirender. |
| Header CSV lama | File lama diarsipkan otomatis sebelum header baru ditulis. |

---

## 13. Crosscheck dengan Firmware

- **Fitur**: `schema.FEATURES` = urutan yang dikirim `firmware/src/telemetry.cpp`. Host test memvalidasi satu JSON firmware terhadap `schema.py`.
- **Timestamp**: selalu ada; epoch bila NTP sinkron, uptime bila belum.
- **PWM**: firmware boot langsung berputar di PWM 200 (F4); serial `P 200` dan `S H02` tersedia untuk koleksi.
- **QoS**: command QoS 1, telemetry QoS 0, status QoS 0, service QoS 0 (firmware subscribe) / QoS 1 (dashboard publish LWT).
- **Last Will**: ESP32 dan dashboard sama-sama memasang LWT `NO_DATA` ke `service`.
- **Perilaku aktuator**: ACK hanya mute buzzer; RESTART melepas kunci + PROBATION 10 detik; MAINTENANCE mengunci motor dan menyalakan LED merah sampai pulih.
- **F9**: saat masuk `LOCKED`, firmware mengirim satu frame terakhir (`locked:true`, `mode:"LOCKED"`) lalu berhenti mengirim; telemetry hidup lagi saat `PROBATION`.
- **Tanpa commissioning**: tidak ada baseline NVS, tidak ada `Preferences sp3`, tidak ada mode komisi.
- **LLM**: hanya lapisan penjelasan; tidak menambah topik, tidak mengubah command, bukan pengambil keputusan.

---

## 14. Konfigurasi Environment

| Variabel | Default | Arti |
|----------|---------|------|
| `SP_BROKER` | `broker.hivemq.com` | Host MQTT. |
| `SP_PORT` | `1883` | Port MQTT. |
| `SP_MODEL` | `ml/model.pkl` | Artefak model 12 fitur. |
| `SP_ALLOW_STUB` | `1` | Izinkan stub ditampilkan dengan banner. |
| `SP_GEMINI_MODEL` | `gemini-3.8-flash` | Model Gemini (menunggu konfirmasi PM). |
| `SP_GEMINI_TIMEOUT` | `12` | Timeout Gemini (detik). |
| `SP_GEMINI_CACHE_TTL` | `300` | TTL cache penjelasan (detik). |
| `SP_ALLOW_KEY_INPUT` | `0` | `1` = tampilkan input key di sidebar (dev). |

Dependensi ada di `requirements.txt`; secrets dan log lokal diabaikan lewat `.gitignore`.

---

*Spesifikasi ini menjadi acuan crosscheck antara `app.py`, `schema.py`, notebook Colab, dan firmware ESP32. PRD terbaru yang dirujuk feedback adalah PWM 200 / 18 sesi; file PRD di repo masih Revisi 1 (3 level PWM) dan perlu diperbarui oleh PM.*
