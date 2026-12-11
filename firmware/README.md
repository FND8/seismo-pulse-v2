# Firmware ESP32 — SeismoPulse v3

Firmware ini **mengukur dan mengeksekusi**, tidak mengambil keputusan.
Status HEALTHY / WATCH / MAINTENANCE datang dari service inference
(`app.py` di notebook Stage 3) lewat MQTT.

```
MPU6050 + DHT22 ──> hitung fitur ──> JSON tiap 2 dtk ──> MQTT telemetry
                                                          │
LED / buzzer / LCD / motor <── MQTT command <── app.py <───┘
```

## Isi folder

| Berkas | Isi |
| --- | --- |
| `platformio.ini` | pin platform, library, dan host MQTT |
| `include/config.h` | pin, timing, topik, baseline default |
| `include/secrets.example.h` | contoh kredensial WiFi |
| `src/main.cpp` | `setup`/`loop`, tombol, watchdog, commissioning |
| `src/sensors.*` | MPU6050 (akses register langsung) + DHT22 di task core 0 |
| `src/features.*` | RMS, EMA, Δ%, baseline dari NVS |
| `src/actuators.*` | state machine LED/buzzer/motor/LCD |
| `src/net.*` | WiFi + MQTT, Last Will, auto-reconnect |
| `src/telemetry.*` | penyusun JSON (tanpa Arduino, bisa diuji di host) |
| `test/host/` | uji host: kontrak schema + state machine |

## Wiring

| Fungsi | GPIO | Catatan |
| --- | --- | --- |
| SDA (MPU6050 + LCD) | 21 | satu bus I2C, 400 kHz |
| SCL | 22 | |
| DHT22 data | 14 | pull-up 10 kΩ ke 3V3 |
| Buzzer | 33 | aktif HIGH |
| LED hijau | 16 | 220 Ω |
| LED merah | 4 | 220 Ω |
| Tombol ACK/RUN | 13 | `INPUT_PULLUP`, tekan ke GND |
| ENA L298N | 25 | jumper ENA dilepas, LEDC kanal 0 |
| IN1 / IN2 | 26 / 27 | |

MPU6050 di 0x68, LCD I2C di 0x27. Semua modul 3V3 kecuali motor.

## Build dan flash

```bash
cd firmware
cp include/secrets.example.h include/secrets.h   # isi WiFi Anda
pio run                 # kompilasi
pio run -t upload       # flash
pio device monitor      # 115200 baud
```

`include/secrets.h` tidak boleh di-commit (lihat `.gitignore`). Di Wokwi,
`config.h` otomatis memakai `Wokwi-GUEST`.

## Perilaku

| Status dari service | Motor | LED | Buzzer |
| --- | --- | --- | --- |
| belum ada command | mati | merah kedip lambat | diam |
| `HEALTHY` | jalan | hijau | diam |
| `WATCH` | jalan | merah kedip | diam |
| `MAINTENANCE` | **mati, terkunci** | merah tetap | bunyi |

- **ACK** (tombol pendek / topik `ack`) hanya membisukan buzzer. Motor tetap terkunci.
  Command `MAINTENANCE` berikutnya tidak membatalkan ACK.
- **RUN** (tombol ditahan 2 detik) melepas kunci dan masuk **PROBATION 10 detik**:
  motor berputar, tetapi satu prediksi `MAINTENANCE` langsung mengunci ulang.
  Ini menyelesaikan dua kalimat PRD yang saling bertabrakan ("alarm bertahan
  sampai model memprediksi pulih" vs "motor hanya dinyalakan operator").
- Model tidak boleh membuka kunci sendiri: selama `LOCKED`, status `HEALTHY`
  diabaikan.
- Command berhenti > 10 detik → LCD "NO DATA", motor bertahan di keadaan
  terakhir. Firmware tidak menebak.

## Kontrak MQTT

Publish tiap 2 detik ke `sic8/samsul/predictive/telemetry`:

```json
{"v":1,"device":"sp-esp32-samsul","session_id":"s01","ts":1765363200.123,
 "pwm":180,"vib_rms":0.1832,"vib_ema":0.1801,"delta_pct":0.06,
 "temp":29.50,"hum":61.25,"dht_ok":true,"samples":398}
```

- `ts` hanya dikirim bila NTP sudah sinkron. Tanpa itu service akan
  menghitung latensi dari tahun 1970.
- Subscribe `command` (`{"status":"WATCH","confidence":0.71}`) dan
  `ack` (`{"cmd":"ACK"}` / `{"cmd":"RUN"}`).
- Last Will: `{"v":1,"status":"NO_DATA","reason":"lwt"}` ke topik `service`.

**Batasan:** `PubSubClient` hanya mendukung QoS 0 untuk subscribe. Command
dikirim ulang tiap jendela oleh service, jadi satu pesan hilang pulih dalam
2 detik. Watchdog 10 detik menjadi jaring keduanya.

## Mode USB (serial)

Setiap jendela juga dicetak sebagai satu baris JSON ke Serial (115200),
sehingga `tools/serial_bridge.py` bisa meneruskannya ke MQTT. Masukan dari
Serial menerima `ACK`, `RUN`, atau JSON command yang sama seperti MQTT —
berguna untuk menguji aktuator tanpa broker.

Baris diagnostik selalu diawali `#DBG`, sehingga bridge mengabaikannya.

## Commissioning baseline

Δ% hanya bermakna kalau baseline per level PWM benar. Tahan tombol saat
boot (sebelum LCD menyala) untuk masuk mode ini:

1. Motor berputar di 120 → 180 → 240.
2. Tiap level direkam 1 jendela settling + 4 jendela sampel.
3. Rata-rata RMS disimpan ke NVS (`Preferences`, namespace `sp3`).
4. Total ±30 detik, lalu "KOMPISI selesai".

Tanpa commissioning, firmware memakai konstanta `BASE_PWM_*` di `config.h`
yang hanya perkiraan.

## Uji

```bash
cd firmware
python test/host/run_tests.py
```

Yang diuji (42 asersi, semuanya lulus):

1. **Kontrak** — JSON dari `telemetry.cpp` (kode C++ asli) divalidasi oleh
   `schema.py` yang diekstrak langsung dari notebook, lalu diproses model
   stub sampai keluar status.
2. **State machine** — `actuators.cpp` dijalankan di atas mock Arduino:
   lock, ACK, ACK vs command berulang, PROBATION, watchdog, commissioning,
   isi LCD.

Kompilasi firmware untuk `esp32dev` (Arduino core 2.0.17) bersih tanpa
warning, RAM 14,2 %, flash 59,7 %.

## Yang belum teruji

- Perangkat keras nyata: I2C MPU6050/LCD, karakter getaran motor, dan
  kestabilan daya saat motor start.
- Wokwi. Simulatornya tidak bisa menggerakkan MPU6050 secara dinamis,
  sehingga Δ% akan mendekati −100 % dan hanya pipa data yang teruji.
- Pengiriman WiFi nyata (kode kompilasi, tetapi belum dijalankan di udara).

## Catatan model

Firmware tidak berisi ambang batas. Kalau `app.py` masih memakai model stub
(`STUB-0.0`), semua status yang dihasilkan bukan bukti kinerja model.
