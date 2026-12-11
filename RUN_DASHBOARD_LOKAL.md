# Menjalankan Dashboard SeismoPulse v3 Secara Lokal

*Petunjuk untuk menjalankan dashboard Streamlit di VS Code atau komputer lokal (tanpa Colab).*

---

## 📋 Daftar Prasyarat

### 1. Python & Environment
```bash
# Pastikan Python 3.10+ terinstal
python --version

# Buat virtual environment (rekomendasi)
python -m venv .venv

# Aktifkan environment
# Windows:
. .venv\Scripts\activate

# Linux / Mac:
source .venv/bin/activate

# Instal paket yang dibutuhkan
pip install streamlit==1.68.0 \
             paho-mqtt \
             pandas \
             scikit-learn \
             joblib \
             plotly \
             numpy==2.5.5 \
             pandas==3.1.2
```

### 2. File yang Harus Ada di Folder Sama-Sama
Letakkan 3 file ini di satu folder (misal: `C:\Users\denny\samsul\project_dashboard/`):

| File | Dibuat dari | Deskripsi |
|------|-------------|-----------|
| `schema.py` | Sel 3 Notebook | Kontrak pesan MQTT (FEATURES, topik, thresholds) |
| `app.py` | Sel 6 Notebook | Dashboard Streamlit (inference + UI) |
| `ml/model.pkl` | Sel 5 Notebook | Artefak model (sudah berisi `STUB-0.0`) |

**Catatan:** File-file ini sudah ada di folder `sandbox/` dari eksekusi notebook sebelumnya. Anda bisa menyalinnya ke folder baru.

---

## 🚀 Cara Menjalankan

### Langkah 1: Aktifkan Environment
```bash
# Windows
. .venv\Scripts\activate

# Lihat versi streamlit
streamlit --version  # Harusnya 1.68.0
```

### Langkah 2: Jalankan Dashboard
```bash
streamlit run app.py
```

**Output yang diharapkan:**
```
Streamlit v1.68.0
You can view your app in your browser at http://localhost:8501
...
```

Buka browser di `http://localhost:8501`.

---

## 🖥️ Antarmuka Dashboard

Setelah terbuka, Anda akan melihat:

### Atas (5 Kartu Metrik)
| Kartu | Isi |
|-------|-----|
| **Status** | HEALTHY / WATCH / MAINTENANCE |
| **Confidence** | Persentase keyakinan (0-100%) |
| **delta** | Nilai Δ% terkini |
| **Suhu** | Suhu DHT22 (°C) |
| **Latensi** | Waktu telemetry → command (ms) |

### Kiri: Grafik Delta (per jendela 2 detik)
- Garis biru: nilai Δ% dari waktu ke waktu
- Referensi: garis merah terang = ambang WATCH (25), garis merah tua = ambang MAINTENANCE (55)

### Kanan: Grafik p(MAINTENANCE)
- Garis merah: probabilitas kondisi MAINTENANCE
- Garis putus-putus: ambang 0.65

### Sidebar Kiri Atas
- **Toggle:** "Mode simulasi (tanpa MQTT)"
- **Diagnostik:** Broker, Model, Data Source, Threshold
- **Catatan:** "ACK hanya membisurkan buzzer. RUN melepas kunci motor."

### Bawah: 3 Tombol Aksi
| Tombol | Fungsi |
|--------|--------|
| **ACK - bisukan buzzer** | Hentikan bunyi alarm (motor tetap terkunci) |
| **RUN - lepas kunci motor** | Melepas kunci, motor berputar, masuk mode PROBATION 10 detik |
| **Unduh log sesi (CSV)** | Simpan `logs/feedback.csv` ke komputer |

---

## 🌐 Konfigurasi MQTT (Opsional)

Dashboard akan otomatis connect ke broker. Ada 2 opsi:

### Opsi A: Gunakan Broker Publik (Sudah Divalidasi)
- Tidak perlu konfigurasi tambahan
- Akan connect ke `broker.hivemq.com:1883` otomatis

### Opsi B: Gunakan Broker Lokal (Misal Mosquitto di Laptop)
```bash
# Atau jalankan dengan environment variable:
set SP_BROKER=localhost
set SP_PORT=1883

# Atau langsung edit app.py baris 578:
BROKER = os.environ.get("SP_BROKER", "broker.hivemq.com")
```

### Opsi C: Hanya Mode Simulasi (Tanpa Broker)
1. Jalankan `streamlit run app.py`
2. Di sidebar, aktifkan toggle: **"Mode simulasi (tanpa MQTT)"**
3. Dashboard akan menghasilkan data sintetis setiap 5 detik secara lokal
4. Tidbutuh broker atau ESP32

---

## 🔗 Integrasi dengan ESP32 (Opsional)

Jika ingin baca data dari modul ESP32 via USB:

### A. Via Serial Monitor
1. Connect ESP32 ke USB laptop
2. Buka Serial Monitor di VS Code (baud 115200)
3. Atau pakai script Python:
   ```python
   import serial, json
   ser = serial.Serial('COM3', 115200, timeout=1)
   while True:
       line = ser.readline().decode().strip()
       if line.startswith("{") and "vib_rms" in line:
           data = json.loads(line)
           # Kirim ke proses lain atau tampilkan
   ```

### B. Via MQTT dari ESP32
1. Flash firmware `SeismoPulse.ino` ke ESP32
2. Pastikan `secrets.h` isi WiFi (SSID & Pass)
3. ESP32 akan publish ke `sic8/samsul/predictive/telemetry` tiap 2 detik
4. Dashboard akan menerima data real-time otomatis
5. Tekan ACK/RUN di dashboard → terkirim ke ESP32 via topic `command`/`ack`

---

## 📁 Struktur File yang Dibutuhkan

Letakkan file-file ini di satu folder:

```
project_dashboard/
├─ app.py              ← Dashboard Streamlit (wajib)
├─ schema.py           ← Kontrak pesan (wajib)
├─ ml/                 ← Folder model (opsional)
│   └─ model.pkl       ← Artefak model STUB-0.0 (sudah ada)
├─ data/               ← Folder data (opsional)
│   └─ raw/            ← sessions.csv (sintetis, buat test)
├─ logs/               ← Log feedback (akan otomatis terbuat saat running)
│   └─ feedback.csv    ← Terisi saat ada prediksi + label
├─ .venv/              ← Virtual environment
├─ requirements.txt    ← (opsional, daftar paket)
└─ RUN_DASHBOARD_LOKAL.md  ← File panduan ini
```

---

## 🛠 Troubleshooting Umum

### Masalah: `ModuleNotFoundError: No module named 'streamlit'`
**Solusi:** Pastikan virtual environment aktif:
```bash
. .venv\Scripts\activate  # Windows
# atau
source .venv/bin/activate  # Linux/Mac
pip install -r requirements.txt  # atau install manual
```

### Masalah: `Connection refused` / broker tidak terhubung
**Solusi:**
- Cek `SP_BROKER` dan `SP_PORT` di environment (`echo %SP_BROKER%`)
- Atau aktifkan "Mode simulasi" di sidebar dashboard
- Pastikan port 8501 tidak digunakan proses lain: `netstat -an | findstr 8501`

### Masalah: `Invalid schema` / field hilang saat validasi telemetry
**Solusi:**
- Pastikan `schema.py` diambil dari sel 3 notebook (tidak boleh diganti manually)
- Cek urutan `FEATURES` di `app.py` dan firmware harus sesuai
- Gunakan `streamlit run app.py` lalu coba kirim payload manual via MQTT test

### Masalah: Tombol ACK/RUN tidak bekerja
**Solusi:**
- Pastikan MQTT connected (lihat di sidebar kiri atas: "Broker ... terhubung")
- Cek broker bisa diterima pesan ke topic `command`/`ack`
- Atau aktifkan toggle "Mode simulasi" di sidebar

### Masalah: LCD/Latin karakter aneh di dashboard
**Solusi:** Pastikan font dukungan Unicode di komputer, atau kurangi karakter khusus di logika baca sensor.

---

## 📅 Alur Kerja Lengkap

### Skenario 1: Hanya Dashboard (Tanpa ESP32)
```bash
# 1. Buat venv & install
python -m venv .venv
. .venv\Scripts\activate
pip install streamlit paho-mqtt pandas scikit-learn joblib plotly

# 2. Salin file ke folder
# - schema.py (dari sel 3 notebook)
# - app.py (dari sel 6 notebook)
# - ml/model.pkl (dari sel 5 notebook)

# 3. Jalankan
streamlit run app.py

# 4. Aktifkan "Mode simulasi" di sidebar
# 5. Lihat metrik, grafik, tekan ACK/RUN
# 6. Unduh logs/feedback.csv
```

### Skenario 2: Dashboard + ESP32 (MQTT)
```bash
# Semua langkah skenario 1
# + Flash firmware ESP32 (SeismoPulse.ino)
# + Isi secrets.h dengan WiFi
# + Pastikan ESP32 terhubung ke WiFi
# + Dashboard akan otomatis terima telemetry dari ESP32
```

### Skenario 3: Dashboard + ESP32 via Serial
```bash
# Semua langkah skenario 1
# + Connect ESP32 via USB
# + Baca serial di script Python terpisah
# + Dashboard tetap jalan, data bisa dari keduanya
```

---

## 📞 Bantuan

Jalanya kendala yang tidak tercover di atas:
1. Cek `logs/streamlit.log` untuk error detail
2. Jalankan `streamlit run app.py --logger.level=info` untuk output lengkap
3. Atau kun di kolom komentar di proyek ini

---

*File ini dibuat berdasarkan SeismoPulse v3 Stage 3 (SIC 8), PRD revisi v0.2, 10 Des 2026.*
*Semua kode berasal dari notebook `SeismoPulse_v3_Stage3_Colab.ipynb` dan firmware `firmware/src/`.*