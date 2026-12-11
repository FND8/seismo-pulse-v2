# Panduan integrasi SeismoPulse: ESP32, AI, dan dashboard

Dec 10, 2026 · @yow

ESP32, model AI, dan dashboard hanya terhubung lewat broker MQTT HiveMQ. Model AI dan dashboard berjalan dalam satu program Python (`app.py`) di laptop. ESP32 tidak pernah bicara langsung dengan laptop, jadi tiap bagian bisa dikerjakan dan diuji terpisah asalkan kontrak data di bagian berikutnya dipatuhi.

## Alur data dan pembagian kerja

ESP32 mengirim 12 fitur getaran tiap 2 detik. `app.py` menerima data itu, memprediksi kelas dengan model dari Colab, menampilkan hasilnya, lalu mengirim status balik ke ESP32 untuk menyalakan LED, buzzer, LCD, atau mematikan motor.

&#91;embedded content: arsitektur integrasi · ESP32, broker, laptop, Colab\]

| Bagian | Penanggung jawab | Dikerjakan di | Hasil yang diserahkan |
| --- | --- | --- | --- |
| Firmware ESP32 (sensor, fitur, MQTT, aktuator, latch) | Ilyas dan Farrell | Arduino IDE atau PlatformIO | Kode `.ino` yang publish telemetry dan menjalankan command |
| Training model | William | Google Colab | `model.joblib` berisi model dan daftar fitur |
| Dashboard dan inferensi | Farrell | VS Code, lokal di laptop | `app.py` + `sim_publisher.py` |
| Broker | Farrell | HiveMQ | Host, port, dan akun yang dibagikan secara privat |

Colab hanya dipakai untuk training. Streamlit dijalankan di laptop karena harus hidup terus selama demo, dan laptop sudah terpasang ke ESP32 lewat USB.

## Kontrak data

Nama fitur, urutan fitur, dan nama field JSON harus sama persis di firmware, notebook Colab, dan `app.py`. Kalau satu huruf saja berbeda, model akan menerima kolom yang salah tanpa error yang jelas.

### Topik MQTT

| Topik | Arah | QoS | Frekuensi | Isi |
| --- | --- | --- | --- | --- |
| `sic8/samsul/predictive/telemetry` | ESP32 ke laptop | 0 | tiap 2 s, berhenti saat latch | timestamp, session\_id, pwm, 12 fitur, temp, hum |
| `sic8/samsul/predictive/command` | laptop ke ESP32 | 1 | tiap prediksi atau tombol ditekan | status + confidence, atau cmd ACK / RESTART |

### Urutan 12 fitur

Salin daftar ini apa adanya ke Colab dan `app.py`. Firmware memakai nama yang sama sebagai key JSON.

```python
FEATURES = ["rms_x", "p2p_x", "kurt_x", "crest_x",
            "rms_y", "p2p_y", "kurt_y", "crest_y",
            "rms_z", "p2p_z", "kurt_z", "crest_z"]
```

Suhu, kelembapan, dan PWM tidak masuk `FEATURES`. Suhu dan kelembapan hanya ditampilkan di dashboard, dan PWM hanya metadata, supaya model tidak belajar dari hal di luar getaran.

### Contoh payload

Telemetry (ESP32 ke laptop):

```json
{"timestamp": 1765350000, "session_id": "H03", "pwm": 180,
 "rms_x": 0.112, "p2p_x": 0.410, "kurt_x": 3.02, "crest_x": 2.90,
 "rms_y": 0.098, "p2p_y": 0.371, "kurt_y": 2.95, "crest_y": 2.81,
 "rms_z": 0.143, "p2p_z": 0.522, "kurt_z": 3.10, "crest_z": 2.77,
 "temp": 29.4, "hum": 71.0}
```

Command (laptop ke ESP32), salah satu dari tiga bentuk:

```json
{"status": "WATCH", "confidence": 0.87}
{"cmd": "ACK"}
{"cmd": "RESTART"}
```

Nilai pada contoh di atas hanya ilustrasi format, bukan hasil pengukuran. Label kelas di model harus persis `HEALTHY`, `WATCH`, dan `MAINTENANCE`, karena firmware membandingkan teks ini.

## Untuk William: training di Colab

William menyerahkan satu file `model.joblib` yang berisi model terpilih dan daftar `FEATURES`. Data training berasal dari CSV yang direkam `app.py` dalam mode koleksi. Dengan begitu, fitur saat training dihitung dengan cara yang sama persis dengan fitur saat demo.

1. Muat semua CSV koleksi, lalu jalankan cleaning sesuai laporan: buang baris kosong, duplikat, nol tidak valid, dan 5 detik pertama tiap sesi.
2. Bentuk `X = df[FEATURES]`, `y = df["label"]`, dan `groups = df["session_id"]`.
3. Bandingkan Decision Tree (baseline) dan Random Forest (`n_estimators` 50 sampai 100, `max_depth` sekitar 8, `class_weight="balanced"`) dengan `StratifiedGroupKFold(n_splits=5)`.
4. Pilih model dengan aturan di laporan: RF dipakai hanya jika recall MAINTENANCE atau macro F1 lebih tinggi dan simpangan baku antar-fold lebih kecil. Kalau tidak, pakai DT.
5. Latih ulang model terpilih pada seluruh data, lalu simpan.

```python
import joblib, sklearn
model.fit(X, y)
joblib.dump({"model": model, "features": FEATURES}, "model.joblib")
print(sklearn.__version__)   # kirim angka ini ke Farrell
```

Versi scikit-learn di laptop Farrell harus sama dengan versi di Colab. Model joblib bisa gagal dimuat atau memberi hasil berbeda kalau versinya tidak sama.

Sebelum diserahkan, cek tiga hal:

- [ ] `model.classes_` berisi persis `HEALTHY`, `MAINTENANCE`, `WATCH`
- [ ] `model.predict_proba` bisa dipanggil (DT dan RF sama-sama mendukung)
- [ ] Prediksi 5 baris CSV contoh di Colab sudah dicatat, untuk dicocokkan dengan hasil di laptop

## Untuk Farrell: app.py di VS Code

Satu program `app.py` punya dua mode. **Mode koleksi** merekam telemetry ke CSV dengan label sesi dan tidak mengirim command apa pun, supaya motor tidak dimatikan saat merekam kelas MAINTENANCE. **Mode prediksi** memuat `model.joblib`, memprediksi tiap pesan, lalu mengirim status ke ESP32.

### Struktur folder

```text
seismopulse-dashboard/
  app.py
  sim_publisher.py
  model.joblib            # dari William
  requirements.txt
  data/                   # CSV hasil koleksi
  .streamlit/secrets.toml # kredensial, jangan di-commit
  .gitignore
```

`requirements.txt`:

```text
streamlit>=1.37
paho-mqtt>=2.0
pandas
joblib
scikit-learn==<isi dengan versi dari Colab>
```

### app.py

Streamlit menjalankan ulang seluruh script setiap ada interaksi. Karena itu klien MQTT dibuat sekali dengan `@st.cache_resource` dan prediksi dilakukan di callback MQTT, bukan di kode tampilan. Paho otomatis menyambung ulang kalau koneksi putus, dan `on_connect` men-subscribe ulang topik (uji T-11).

```python
import collections, csv, json, time
from pathlib import Path

import joblib
import pandas as pd
import paho.mqtt.client as mqtt
import streamlit as st

P = "sic8/samsul/predictive"
TEL, CMD = f"{P}/telemetry", f"{P}/command"
FEATURES = ["rms_x", "p2p_x", "kurt_x", "crest_x",
            "rms_y", "p2p_y", "kurt_y", "crest_y",
            "rms_z", "p2p_z", "kurt_z", "crest_z"]
COLUMNS = ["timestamp", "session_id", "pwm", *FEATURES, "temp", "hum", "label"]
DATA = Path("data")


@st.cache_resource
def load_model():
    if not Path("model.joblib").exists():
        return None                      # fase koleksi: belum ada model
    b = joblib.load("model.joblib")
    assert b["features"] == FEATURES, "Urutan fitur model beda dengan app.py"
    return b["model"]


def save_row(d):
    DATA.mkdir(exist_ok=True)
    f = DATA / f"koleksi_{time.strftime('%Y%m%d')}.csv"
    new = not f.exists()
    with f.open("a", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, extrasaction="ignore")
        if new:
            w.writeheader()
        w.writerow(d)


@st.cache_resource
def start_mqtt():
    model = load_model()
    state = {"collect": False, "label": "HEALTHY", "connected": False}
    buf = collections.deque(maxlen=300)

    def on_connect(c, u, flags, rc, props):
        state["connected"] = not rc.is_failure
        c.subscribe(TEL, qos=0)

    def on_disconnect(c, u, flags, rc, props):
        state["connected"] = False

    def on_message(c, u, msg):
        try:
            d = json.loads(msg.payload)
            if state["collect"]:
                d["label"] = state["label"]
                save_row(d)
                d["status"], d["confidence"] = "KOLEKSI", None
            elif model is None:
                d["status"], d["confidence"] = "TANPA MODEL", None
            else:
                x = pd.DataFrame([[d[f] for f in FEATURES]], columns=FEATURES)
                proba = model.predict_proba(x)[0]
                i = int(proba.argmax())
                d["status"] = str(model.classes_[i])
                d["confidence"] = float(proba[i])
                c.publish(CMD, json.dumps({"status": d["status"],
                          "confidence": round(d["confidence"], 2)}), qos=1)
            buf.append(d)
        except Exception as e:           # pesan rusak tidak boleh mematikan thread
            print("pesan dilewati:", e)

    cfg = st.secrets["mqtt"]
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    c.username_pw_set(cfg["username"], cfg["password"])
    if cfg.get("tls", True):
        c.tls_set()
    c.on_connect, c.on_disconnect, c.on_message = on_connect, on_disconnect, on_message
    c.connect(cfg["host"], int(cfg["port"]))
    c.loop_start()                       # thread MQTT di belakang
    return c, buf, state


client, buf, state = start_mqtt()

st.title("SeismoPulse")
with st.sidebar:
    state["collect"] = st.toggle("Mode koleksi data", value=state["collect"])
    state["label"] = st.selectbox("Label sesi", ["HEALTHY", "WATCH", "MAINTENANCE"],
                                  disabled=not state["collect"])
    st.write("Broker:", "terhubung" if state["connected"] else "terputus")


@st.fragment(run_every=2)
def panel():
    if not buf:
        st.info("Menunggu data dari ESP32...")
        return
    df = pd.DataFrame(list(buf))
    last = df.iloc[-1]
    conf = f"{last['confidence']:.0%}" if pd.notna(last["confidence"]) else "-"
    st.metric("Status", last["status"], conf)
    if last["status"] == "MAINTENANCE":
        st.error("Motor berhenti (latch). Tekan Restart setelah beban diperiksa.")
    st.line_chart(df[["rms_x", "rms_y", "rms_z"]])
    st.caption(f"Sesi {last['session_id']} · PWM {last['pwm']} · "
               f"suhu {last['temp']} °C · kelembapan {last['hum']} %")


panel()

c1, c2 = st.columns(2)
if c1.button("ACK (matikan buzzer)"):
    client.publish(CMD, json.dumps({"cmd": "ACK"}), qos=1)
if c2.button("Restart motor"):
    client.publish(CMD, json.dumps({"cmd": "RESTART"}), qos=1)
```

Jalankan dengan `streamlit run app.py`. Setelah `model.joblib` diganti, hentikan lalu jalankan ulang app supaya cache model ikut terganti.

### sim\_publisher.py (mode simulasi, uji T-10)

Script ini mem-publish baris CSV ke topik telemetry tiap 2 detik, jadi dashboard dan model bisa diuji tanpa hardware.

```python
import csv, json, sys, time, tomllib
import paho.mqtt.client as mqtt

cfg = tomllib.load(open(".streamlit/secrets.toml", "rb"))["mqtt"]
c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
c.username_pw_set(cfg["username"], cfg["password"])
if cfg.get("tls", True):
    c.tls_set()
c.connect(cfg["host"], int(cfg["port"]))
c.loop_start()

with open(sys.argv[1], newline="") as f:
    for row in csv.DictReader(f):
        row.pop("label", None)
        d = {k: (v if k == "session_id" else float(v)) for k, v in row.items()}
        c.publish("sic8/samsul/predictive/telemetry", json.dumps(d))
        print(d["session_id"], "terkirim")
        time.sleep(2)
```

Pakai: `python sim_publisher.py data/koleksi_20261210.csv` (butuh Python 3.11 ke atas untuk `tomllib`). Jangan jalankan simulasi saat ESP32 juga mengirim data, karena keduanya masuk ke topik yang sama.

## Firmware ESP32: bagian MQTT dan latch

Bagian ini hanya mengatur sambungan ke broker dan reaksi terhadap command. Pembacaan 256 sampel MPU6050, perhitungan 12 fitur, dan pin mengikuti PRD. Library yang dipakai: `PubSubClient` dan `ArduinoJson` (versi 7).

Aturan latch: setelah status MAINTENANCE, motor mati, buzzer bunyi, dan ESP32 berhenti mengirim telemetry. Prediksi baru diabaikan sampai operator menahan tombol 2 detik atau menekan Restart di dashboard. ACK hanya mematikan buzzer.

```cpp
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include "secrets.h"   // WIFI_SSID, WIFI_PASS, MQTT_HOST, MQTT_PORT, MQTT_USER, MQTT_PASS

const char* TOPIC_TEL = "sic8/samsul/predictive/telemetry";
const char* TOPIC_CMD = "sic8/samsul/predictive/command";

WiFiClientSecure net;          // HiveMQ Cloud (TLS, port 8883)
PubSubClient mqtt(net);
bool latched = false;
unsigned long lastSend = 0;

void onCommand(char* topic, byte* payload, unsigned int len) {
  JsonDocument doc;
  if (deserializeJson(doc, payload, len)) return;   // JSON rusak: abaikan

  const char* cmd = doc["cmd"] | "";
  if (strcmp(cmd, "ACK") == 0)     { buzzerOff(); return; }
  if (strcmp(cmd, "RESTART") == 0) { releaseLatch(); return; }

  if (latched) return;                               // abaikan prediksi saat latch
  const char* status = doc["status"] | "";
  float conf = doc["confidence"] | 0.0;
  showStatus(status, conf);                          // LED + LCD
  if (strcmp(status, "MAINTENANCE") == 0) {
    motorOff();
    buzzerOn();
    latched = true;
  }
}

void releaseLatch() {
  latched = false;
  buzzerOff();
  motorOn();
  lastSend = millis();   // beri jeda sebelum kirim data lagi
}

void reconnect() {
  while (!mqtt.connected()) {
    String id = "seismopulse-" + String((uint32_t)ESP.getEfuseMac(), HEX);
    if (mqtt.connect(id.c_str(), MQTT_USER, MQTT_PASS)) {
      mqtt.subscribe(TOPIC_CMD, 1);                 // subscribe ulang tiap reconnect
    } else {
      delay(2000);
    }
  }
}

void publishTelemetry() {
  JsonDocument doc;
  doc["timestamp"] = millis() / 1000;
  doc["session_id"] = SESSION_ID;
  doc["pwm"] = currentPwm;
  doc["rms_x"] = f.rms[0];  doc["p2p_x"] = f.p2p[0];  doc["kurt_x"] = f.kurt[0];  doc["crest_x"] = f.crest[0];
  doc["rms_y"] = f.rms[1];  doc["p2p_y"] = f.p2p[1];  doc["kurt_y"] = f.kurt[1];  doc["crest_y"] = f.crest[1];
  doc["rms_z"] = f.rms[2];  doc["p2p_z"] = f.p2p[2];  doc["kurt_z"] = f.kurt[2];  doc["crest_z"] = f.crest[2];
  doc["temp"] = temp;
  doc["hum"] = hum;
  char out[640];
  serializeJson(doc, out);
  mqtt.publish(TOPIC_TEL, out);                      // QoS 0
}

void setup() {
  Serial.begin(115200);
  // inisialisasi I2C, MPU6050, LCD, DHT22, L298N, LED, buzzer, tombol (lihat PRD)
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  while (WiFi.status() != WL_CONNECTED) delay(500);
  net.setInsecure();               // cepat untuk prototipe; lihat bagian keamanan
  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setBufferSize(768);         // default 256 byte tidak cukup untuk 12 fitur
  mqtt.setCallback(onCommand);
  motorOn();
}

void loop() {
  if (!mqtt.connected()) reconnect();
  mqtt.loop();
  if (buttonHeld2s()) releaseLatch();
  if (!latched && millis() - lastSend >= 2000) {
    lastSend = millis();
    readSamples256();              // ~500 Hz, X/Y/Z
    computeFeatures(f);            // kurangi rata-rata, lalu RMS, p2p, kurtosis, crest
    readDht(temp, hum);
    publishTelemetry();
  }
}
```

Catatan penting:

- `readSamples256()` butuh sekitar 0,5 detik. Selama itu `mqtt.loop()` tidak jalan, tetapi masih jauh di bawah keep-alive 15 detik, jadi koneksi aman.
- `SESSION_ID` diganti tiap sesi koleksi (misalnya `H01`, `W01`, `M01`) dan ditulis juga di log sesi. Nilai ini dipakai `StratifiedGroupKFold` sebagai grup.
- Untuk uji latensi T-07, catat `millis()` saat publish dan saat command diterima, lalu cetak selisihnya ke Serial Monitor.
- Kalau broker yang dipakai adalah broker publik HiveMQ (port 1883, tanpa login), ganti `WiFiClientSecure` dengan `WiFiClient`, hapus `setInsecure()`, dan panggil `mqtt.connect(id.c_str())` tanpa username dan password.

## Kredensial dan keamanan

Password WiFi, akun broker, dan API key tidak boleh ada di kode yang di-commit, di laporan, atau di slide. Kredensial dibagikan antaranggota lewat chat pribadi, bukan lewat dokumen ini.

| File | Isi | Masuk Git? |
| --- | --- | --- |
| `.streamlit/secrets.toml` | host, port, username, password broker | Tidak |
| `secrets.h` (firmware) | SSID, password WiFi, akun broker | Tidak |
| `secrets.example.toml` dan `secrets.example.h` | format yang sama dengan nilai kosong | Ya |

Isi `.streamlit/secrets.toml`:

```toml
[mqtt]
host = "<cluster-anda>.hivemq.cloud"
port = 8883
username = "<username>"
password = "<password>"
tls = true
```

Isi `secrets.h`:

```cpp
#define WIFI_SSID  "<ssid>"
#define WIFI_PASS  "<password-wifi>"
#define MQTT_HOST  "<cluster-anda>.hivemq.cloud"
#define MQTT_PORT  8883
#define MQTT_USER  "<username>"
#define MQTT_PASS  "<password>"
```

`.gitignore` minimal:

```text
.streamlit/secrets.toml
secrets.h
data/
__pycache__/
```

Broker publik HiveMQ bisa dibaca dan ditulisi siapa pun yang tahu nama topiknya. Karena command bisa mematikan motor, HiveMQ Cloud dengan akun sendiri lebih aman untuk demo. `setInsecure()` di firmware melewati pemeriksaan sertifikat; koneksi tetap terenkripsi dan cukup untuk prototipe ini.

## Urutan uji integrasi

Sambungkan satu bagian per langkah dan lanjut hanya kalau langkah itu lulus. Kalau langkah 6 gagal, ulangi langkah sebelumnya untuk menemukan sambungan yang putus.

- [ ] **1. ESP32 sendiri.** 12 fitur tercetak di Serial Monitor dan nilainya berubah saat beban dipasang.
- [ ] **2. ESP32 ke broker.** Pesan muncul di topik telemetry lewat HiveMQ Web Client atau MQTT Explorer, tiap sekitar 2 detik.
- [ ] **3. Broker ke laptop (mode koleksi).** `app.py` dengan mode koleksi aktif menulis baris ke `data/koleksi_*.csv` dengan label yang benar.
- [ ] **4. Model offline.** Di laptop, prediksi 5 baris CSV contoh sama dengan hasil yang dicatat William di Colab.
- [ ] **5. Laptop ke ESP32.** Command yang dikirim manual dari web client menyalakan LED, LCD, dan buzzer yang sesuai. MAINTENANCE mematikan motor dan menghentikan telemetry, ACK hanya mematikan buzzer, tombol 2 detik dan RESTART menyalakan motor lagi.
- [ ] **6. Simulasi.** `sim_publisher.py` dengan ESP32 dimatikan menghasilkan status dan grafik di dashboard (T-10).
- [ ] **7. Sistem penuh.** ESP32, broker, dan `app.py` mode prediksi berjalan bersama, lalu jalankan pengujian T-01 sampai T-11 sesuai laporan.

Pertanyaan terbuka: tim belum memastikan apakah memakai HiveMQ Cloud atau broker publik HiveMQ. Kode di dokumen ini memakai HiveMQ Cloud, dan perubahan untuk broker publik ada di catatan bagian firmware.
