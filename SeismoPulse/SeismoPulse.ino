// ============================================================
// SeismoPulse v3 - Firmware ESP32 (versi 1 file .ino untuk Arduino IDE)
// Digabung dari source firmware/src yang sudah diuji di host + PlatformIO.
// Jangan mengedit file ini langsung: ubah firmware/src lalu jalankan
//   python tools/build_ino.py
//
// Peran firmware HANYA: mengukur, mengirim fitur, mengeksekusi keputusan.
// Status HEALTHY / WATCH / MAINTENANCE datang dari service inference via
// MQTT (atau serial saat mode USB). Tidak ada ambang batas di sini.
//
// Kontrak Stage 3: 12 fitur getaran (rms/p2p/kurt/crest untuk X, Y, Z),
// `timestamp` selalu dikirim, PWM 200, perintah manual ACK / RESTART.
//
// ------------------------------------------------------------
// LIBRARY YANG WAJIB DIINSTALL (Arduino IDE > Tools > Manage Libraries):
//   - PubSubClient           (Nick O'Leary)       v2.8.x
//   - ArduinoJson            (Benoit Blanchon)    v6.21.x (v7 juga didukung)
//   - DHT sensor library     (Adafruit)           v1.4.x
//   - Adafruit Unified Sensor(Adafruit)           v1.1.x (dibutuhkan DHT)
//   - LiquidCrystal I2C      (Frank de Brabander) v1.1.x
// (WiFi, Wire sudah termasuk dalam paket board ESP32)
//
// Board: ESP32 Dev Module. Mendukung Arduino-ESP32 core 2.x maupun 3.x
// (pemanggilan LEDC sudah adaptif otomatis).
//
// WiFi: buat file "secrets.h" di folder sketch berisi:
//   #define WIFI_SSID "nama-wifi"
//   #define WIFI_PASS "sandi-wifi"
// Bila tidak ada, dipakai Wokwi-GUEST (untuk simulator Wokwi).
//
// Serial: "S H02" ganti session_id, "P 200" ganti PWM, "ACK", "RESTART".
// ============================================================

#include <Arduino.h>
#include <Wire.h>
#include <WiFi.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include <DHT.h>
#include <LiquidCrystal_I2C.h>
#include <math.h>
#include <stdio.h>
#include <string.h>
#include <sys/time.h>
#include <time.h>

// ArduinoJson: dukung v6 (StaticJsonDocument) dan v7 (JsonDocument).
#if defined(ARDUINOJSON_VERSION_MAJOR) && (ARDUINOJSON_VERSION_MAJOR >= 7)
#define SP_JSON_DOC(name, size) JsonDocument name
#else
#define SP_JSON_DOC(name, size) StaticJsonDocument<size> name
#endif


// ---------- WiFi (dari secrets.h bila ada) ----------
#if __has_include("secrets.h")
#include "secrets.h"
#else
#define WIFI_SSID "Wokwi-GUEST"
#define WIFI_PASS ""
#endif


// ==================== KONFIGURASI ====================
// ============================================================
// SeismoPulse v3 - konfigurasi firmware
// Pin mengikuti PRD (ESP32 DevKit 38 pin). Jangan diubah tanpa
// memperbarui tabel wiring di PRD.
// ============================================================

// ---------- I2C: satu bus untuk MPU6050 (0x68) dan LCD (0x27) ----------
#define PIN_SDA 21
#define PIN_SCL 22
#define I2C_HZ 100000UL

// ---------- Sensor ----------
#define PIN_DHT 14
#define MPU_ADDR 0x68
#define DHT_TYPE DHT22

// ---------- Aktuator ----------
#define PIN_BUZZER 33
#define PIN_LED_GREEN 16
#define PIN_LED_RED 4
#define PIN_BTN 13
#define PIN_ENA 25
#define PIN_IN1 26
#define PIN_IN2 27

// ---------- Akuisisi ----------
#define WINDOW_MS 2000UL
#define SAMPLE_HZ 200
#define SAMPLE_PERIOD_US (1000000UL / SAMPLE_HZ)
#define ACCEL_SCALE 16384.0f   // rentang +-2g

// ---------- Motor ----------
#define MOTOR_PWM_DEFAULT 200
#define PWM_FREQ 1000
#define PWM_RES_BITS 8
#define LEDC_CHANNEL 0

// ---------- Timer perilaku ----------
#define CMD_TIMEOUT_MS 10000UL   // tanpa command selama ini -> NO DATA
#define PROBATION_MS 10000UL     // masa uji setelah operator menekan RESTART
#define PRESS_LONG_MS 2000UL     // tahan tombol = lepas kunci motor
#define DEBOUNCE_MS 50UL
#define BLINK_MS 500UL
#define BUZZER_PERIOD_MS 800UL
#define LCD_PERIOD_MS 1000UL
#define NET_RETRY_MS 2000UL

// ---------- Identitas & topik ----------
#define SCHEMA_VERSION 1
#define DEVICE_ID "sp-esp32-samsul"
#define SESSION_ID "s01"

#ifndef TOPIC_PREFIX
#define TOPIC_PREFIX "sp-contoh-acak"
#endif
#define TOPIC_TELEMETRY TOPIC_PREFIX "/telemetry"
#define TOPIC_COMMAND TOPIC_PREFIX "/command"
#define TOPIC_SERVICE TOPIC_PREFIX "/service"

#ifndef SP_MQTT_HOST
#define SP_MQTT_HOST "broker.hivemq.com"
#endif
#define SP_MQTT_PORT 1883

// ---------- NTP (agar field timestamp berisi epoch) ----------
#define USE_NTP 1
#define NTP_SERVER_1 "pool.ntp.org"
#define NTP_SERVER_2 "time.google.com"

// ---------- LEDC lintas Arduino-ESP32 core 2.x / 3.x ----------
#if defined(ESP_ARDUINO_VERSION_MAJOR) && (ESP_ARDUINO_VERSION_MAJOR >= 3)
#define SP_LEDC_V3 1
#else
#define SP_LEDC_V3 0
#endif

// ==================== TIPE & PROTOTIPE ====================
// Fitur per jendela 2 detik sesuai kontrak Stage 3 (12 fitur getaran).
// Urutan nama di telemetri: rms/p2p/kurt/crest untuk X, Y, Z.
// Suhu/kelembapan hanya untuk dashboard, BUKAN fitur model.
struct WindowFeatures {
  float rms[3];         // [X, Y, Z] RMS komponen AC (g)
  float peak2peak[3];   // [X, Y, Z] max - min sampel mentah (g)
  float kurtosis[3];    // [X, Y, Z] kurtosis Pearson m4 / m2^2
  float crest[3];       // [X, Y, Z] crest factor = peak AC / RMS AC
  uint16_t samples;     // jumlah sampel valid di jendela ini
  bool valid;           // false bila tidak ada sampel sama sekali
  float temp;           // suhu DHT22 (dashboard saja)
  float hum;            // kelembapan DHT22 (dashboard saja)
};

void features_begin();
void features_reset();

// Akumulasi satu sampel akselerasi (g) per sumbu.
void features_accumulate(float ax, float ay, float az);

// Tutup jendela: hitung 12 fitur, lalu reset akumulator.
WindowFeatures features_close();

#include <stddef.h>

// Penyusun JSON telemetri, dipisah dari main.cpp supaya bisa diuji di host
// terhadap schema.py tanpa perangkat keras. Tidak memakai Arduino.h.
//
// Kontrak Stage 3 (12 fitur getaran):
//   rms_x, p2p_x, kurt_x, crest_x,
//   rms_y, p2p_y, kurt_y, crest_y,
//   rms_z, p2p_z, kurt_z, crest_z
// Field `timestamp` SELALU dikirim. Bila NTP belum sinkron, isinya
// millis()/1000 (uptime detik), bukan epoch.
struct Telemetry {
  float rms[3];       // [X, Y, Z] RMS komponen AC (g)
  float p2p[3];       // [X, Y, Z] peak-to-peak sampel mentah (g)
  float kurt[3];      // [X, Y, Z] kurtosis Pearson
  float crest[3];     // [X, Y, Z] crest factor
  float temp;         // suhu DHT22 (dashboard saja)
  float hum;          // kelembapan DHT22 (dashboard saja)
  unsigned pwm;
  unsigned samples;
  bool dht_ok;
  bool locked;        // true bila motor dikunci karena MAINTENANCE
  const char *mode;   // RUNNING / LOCKED / PROBATION / NO_DATA
  bool time_is_epoch; // true = timestamp epoch, false = uptime detik
  long ts_sec;
  long ts_ms;
};

// Menulis satu objek JSON ke `out`. Mengembalikan panjang string,
// atau -1 bila buffer tidak cukup.
int telemetry_json(char *out, size_t len, int schema_version, const char *device,
                   const char *session, const Telemetry &t);

// Status datang dari service inference, bukan dari firmware.
enum MachineStatus : uint8_t {
  ST_NO_DATA = 0,
  ST_HEALTHY,
  ST_WATCH,
  ST_MAINTENANCE,
};

enum RunMode : uint8_t {
  MODE_NO_DATA = 0,
  MODE_RUNNING,
  MODE_LOCKED,     // motor berhenti, menunggu operator
  MODE_PROBATION,  // motor jalan, menunggu keputusan model
};

void actuators_begin();

// Terapkan status dari service inference.
void actuators_apply_status(MachineStatus status, float confidence);

// Watchdog: command berhenti datang. Motor dibiarkan apa adanya.
void actuators_mark_no_data();

// ACK: hanya membisukan buzzer. true bila ada alarm yang dibisukan.
bool actuators_ack();

// RESTART: lepas kunci motor, masuk PROBATION. true bila lock benar-benar dilepas.
bool actuators_restart();

// Pola LED/buzzer non-blocking + refresh LCD.
void actuators_service();

void actuators_set_text(const char *line1, const char *line2);

void actuators_set_pwm(uint16_t pwm);

void actuators_force_running();
void actuators_force_stop();

MachineStatus actuators_status();
RunMode actuators_mode();
float actuators_confidence();
bool actuators_motor_on();
bool actuators_locked();

// String mode untuk field telemetry `mode`.
const char *actuators_mode_text();

typedef void (*StatusCallback)(const char *status, float confidence);
typedef void (*CommandCallback)(const char *command);
// Dipanggil saat topik `service` menerima pesan dari proses lain
// (mis. Last Will dashboard). `online=false` berarti dashboard mati.
typedef void (*ServiceCallback)(const char *src, bool online);

void net_begin(StatusCallback on_status, CommandCallback on_cmd,
               ServiceCallback on_service);
void net_loop();
bool net_connected();
bool net_publish_telemetry(const char *json);
int net_rssi();

// true bila NTP sudah memberi waktu epoch. Bila false, firmware mengirim
// `timestamp` berisi millis()/1000 (uptime detik).
bool net_time_synced();

// ==================== MODUL SENSOR (MPU6050 + DHT22) ====================
#include <DHT.h>
#include <Wire.h>
#include <math.h>

// Register MPU6050 yang dipakai (akses langsung, tanpa library tambahan).
static const uint8_t REG_PWR_MGMT_1 = 0x6B;
static const uint8_t REG_CONFIG = 0x1A;
static const uint8_t REG_SMPLRT_DIV = 0x19;
static const uint8_t REG_ACCEL_CONFIG = 0x1C;
static const uint8_t REG_ACCEL_XOUT_H = 0x3B;

static bool s_mpu_ok = false;
static DHT s_dht(PIN_DHT, DHT_TYPE);

static SemaphoreHandle_t s_dht_mutex = nullptr;
static float s_temp = NAN;
static float s_hum = NAN;

static bool mpu_write(uint8_t reg, uint8_t value) {
  Wire.beginTransmission(MPU_ADDR);
  Wire.write(reg);
  Wire.write(value);
  return Wire.endTransmission() == 0;
}

static bool mpu_read(uint8_t reg, uint8_t *buffer, uint8_t length) {
  Wire.beginTransmission(MPU_ADDR);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom((uint8_t)MPU_ADDR, length) != length) return false;
  for (uint8_t i = 0; i < length; i++) {
    buffer[i] = (uint8_t)Wire.read();
  }
  return true;
}

// DHT22 memblokir ~250 ms, jadi dijalankan di core 0. Kalau dipanggil dari
// loop(), 12% sampel getaran hilang tiap jendela dan RMS menjadi bias.
static void dht_task(void *arg) {
  (void)arg;
  for (;;) {
    float temp = s_dht.readTemperature();
    float hum = s_dht.readHumidity();
    if (!isnan(temp) && !isnan(hum) && s_dht_mutex != nullptr) {
      if (xSemaphoreTake(s_dht_mutex, pdMS_TO_TICKS(200)) == pdTRUE) {
        s_temp = temp;
        s_hum = hum;
        xSemaphoreGive(s_dht_mutex);
      }
    }
    vTaskDelay(pdMS_TO_TICKS(2000));
  }
}

bool sensors_begin() {
  Wire.begin(PIN_SDA, PIN_SCL, I2C_HZ);

  // Bangunkan MPU6050, DLPF 44 Hz, sample rate 200 Hz, rentang +-2g.
  bool ok = mpu_write(REG_PWR_MGMT_1, 0x01) &&
            mpu_write(REG_CONFIG, 0x03) &&
            mpu_write(REG_SMPLRT_DIV, 4) &&
            mpu_write(REG_ACCEL_CONFIG, 0x00);

  if (ok) {
    uint8_t probe[6];
    ok = mpu_read(REG_ACCEL_XOUT_H, probe, sizeof(probe));
  }
  s_mpu_ok = ok;

  s_dht.begin();
  if (s_dht_mutex == nullptr) {
    s_dht_mutex = xSemaphoreCreateMutex();
  }
  if (ok && s_dht_mutex != nullptr) {
    xTaskCreatePinnedToCore(dht_task, "dht22", 3072, nullptr, 1, nullptr, 0);
  }

  // DHT22 butuh waktu stabil setelah power-on.
  vTaskDelay(pdMS_TO_TICKS(1200));
  return s_mpu_ok;
}

bool sensors_mpu_ok() { return s_mpu_ok; }

bool sensors_read_accel(float *ax, float *ay, float *az) {
  if (!s_mpu_ok || ax == nullptr || ay == nullptr || az == nullptr) return false;

  uint8_t raw[6];
  if (!mpu_read(REG_ACCEL_XOUT_H, raw, sizeof(raw))) return false;

  int16_t x = (int16_t)((raw[0] << 8) | raw[1]);
  int16_t y = (int16_t)((raw[2] << 8) | raw[3]);
  int16_t z = (int16_t)((raw[4] << 8) | raw[5]);

  *ax = (float)x / ACCEL_SCALE;
  *ay = (float)y / ACCEL_SCALE;
  *az = (float)z / ACCEL_SCALE;
  return true;
}

bool sensors_dht(float *temp, float *hum) {
  if (s_dht_mutex == nullptr || temp == nullptr || hum == nullptr) return false;
  if (xSemaphoreTake(s_dht_mutex, pdMS_TO_TICKS(50)) != pdTRUE) return false;
  *temp = s_temp;
  *hum = s_hum;
  xSemaphoreGive(s_dht_mutex);
  return !isnan(s_temp) && !isnan(s_hum);
}

// ==================== MODUL FITUR (12 fitur getaran) ====================
#include <math.h>

// Akumulator per sumbu. Momen dihitung dari jumlah pangkat 1..4 sehingga
// tidak perlu menyimpan seluruh sampel di RAM (200 Hz x 2 detik).
static double s_sum[3] = {0.0, 0.0, 0.0};
static double s_sum2[3] = {0.0, 0.0, 0.0};
static double s_sum3[3] = {0.0, 0.0, 0.0};
static double s_sum4[3] = {0.0, 0.0, 0.0};
static float s_min[3] = {0.0f, 0.0f, 0.0f};
static float s_max[3] = {0.0f, 0.0f, 0.0f};
static uint16_t s_samples = 0;

void features_begin() { features_reset(); }

void features_reset() {
  for (int i = 0; i < 3; i++) {
    s_sum[i] = 0.0;
    s_sum2[i] = 0.0;
    s_sum3[i] = 0.0;
    s_sum4[i] = 0.0;
    s_min[i] = 0.0f;
    s_max[i] = 0.0f;
  }
  s_samples = 0;
}

void features_accumulate(float ax, float ay, float az) {
  const float value[3] = {ax, ay, az};
  for (int i = 0; i < 3; i++) {
    const double v = (double)value[i];
    const double v2 = v * v;
    s_sum[i] += v;
    s_sum2[i] += v2;
    s_sum3[i] += v2 * v;
    s_sum4[i] += v2 * v2;
    if (s_samples == 0 || value[i] < s_min[i]) s_min[i] = value[i];
    if (s_samples == 0 || value[i] > s_max[i]) s_max[i] = value[i];
  }
  if (s_samples < 60000) s_samples++;
}

WindowFeatures features_close() {
  WindowFeatures out;
  out.samples = s_samples;
  out.valid = s_samples > 0;
  out.temp = NAN;
  out.hum = NAN;

  for (int i = 0; i < 3; i++) {
    out.rms[i] = 0.0f;
    out.peak2peak[i] = 0.0f;
    out.kurtosis[i] = 0.0f;
    out.crest[i] = 0.0f;
  }
  if (s_samples == 0) return out;

  const double n = (double)s_samples;
  for (int i = 0; i < 3; i++) {
    const double m1 = s_sum[i] / n;                 // mean
    const double m2 = s_sum2[i] / n - m1 * m1;      // varian (komponen AC)
    const double m3 = s_sum3[i] / n
                      - 3.0 * m1 * (s_sum2[i] / n)
                      + 2.0 * m1 * m1 * m1;
    const double m4 = s_sum4[i] / n
                      - 4.0 * m1 * (s_sum3[i] / n)
                      + 6.0 * m1 * m1 * (s_sum2[i] / n)
                      - 3.0 * m1 * m1 * m1 * m1;

    // RMS komponen AC.
    const double rms = (m2 > 0.0) ? sqrt(m2) : 0.0;
    out.rms[i] = (float)rms;

    // Peak-to-peak sampel mentah (max - min).
    out.peak2peak[i] = s_max[i] - s_min[i];

    // Kurtosis Pearson (tanpa -3): m4 / m2^2.
    if (m2 > 1e-12) {
      out.kurtosis[i] = (float)(m4 / (m2 * m2));
    } else {
      out.kurtosis[i] = 0.0f;
    }

    // Crest factor = puncak komponen AC / RMS komponen AC.
    const float dev_up = fabsf(s_max[i] - (float)m1);
    const float dev_down = fabsf((float)m1 - s_min[i]);
    const float peak_ac = dev_up > dev_down ? dev_up : dev_down;
    out.crest[i] = (rms > 1e-6) ? (float)((double)peak_ac / rms) : 0.0f;
  }

  features_reset();
  return out;
}

// ==================== MODUL AKTUATOR (LED/Buzzer/Motor/LCD) ====================
#include <LiquidCrystal_I2C.h>
#include <Wire.h>

static LiquidCrystal_I2C s_lcd(0x27, 16, 2);

static MachineStatus s_status = ST_NO_DATA;
static RunMode s_mode = MODE_NO_DATA;
static float s_conf = 0.0f;

static bool s_buzzer_muted = false;
static bool s_motor_on = false;
static uint16_t s_pwm = MOTOR_PWM_DEFAULT;

static uint32_t s_probation_start = 0;

static uint32_t s_blink_last = 0;
static bool s_blink_phase = false;
static uint32_t s_buzz_last = 0;
static bool s_buzz_phase = false;

static char s_l1[17] = "BOOT";
static char s_l2[17] = "";
static bool s_lcd_dirty = true;
static uint32_t s_lcd_last = 0;

static void pad_copy(const char *src, char *dst, size_t len) {
  size_t width = (len > 0) ? len - 1 : 0;
  size_t i = 0;
  if (src != nullptr) {
    while (i < width && src[i] != '\0') {
      dst[i] = src[i];
      i++;
    }
  }
  while (i < width) dst[i++] = ' ';
  dst[width] = '\0';
}

static void pwm_write(uint16_t value) {
#if SP_LEDC_V3
  ledcWrite(PIN_ENA, value);
#else
  ledcWrite(LEDC_CHANNEL, value);
#endif
}

static void motor_apply(bool on) {
  digitalWrite(PIN_IN1, HIGH);
  digitalWrite(PIN_IN2, LOW);
  pwm_write(on ? s_pwm : 0);
  s_motor_on = on;
}

void actuators_begin() {
  pinMode(PIN_BUZZER, OUTPUT);
  digitalWrite(PIN_BUZZER, LOW);

  pinMode(PIN_LED_GREEN, OUTPUT);
  pinMode(PIN_LED_RED, OUTPUT);
  digitalWrite(PIN_LED_GREEN, LOW);
  digitalWrite(PIN_LED_RED, LOW);

  pinMode(PIN_IN1, OUTPUT);
  pinMode(PIN_IN2, OUTPUT);
#if SP_LEDC_V3
  ledcAttach(PIN_ENA, PWM_FREQ, PWM_RES_BITS);
#else
  ledcSetup(LEDC_CHANNEL, PWM_FREQ, PWM_RES_BITS);
  ledcAttachPin(PIN_ENA, LEDC_CHANNEL);
#endif

  // F4: motor langsung berputar saat boot (PWM 200) supaya mode koleksi
  // tidak butuh command apa pun. Pengaman tetap: MAINTENANCE akan
  // menghentikannya.
  s_pwm = MOTOR_PWM_DEFAULT;
  s_mode = MODE_RUNNING;
  s_status = ST_NO_DATA;
  motor_apply(true);

  s_lcd.init();
  s_lcd.backlight();
  actuators_set_text("BOOT", "menunggu data");
  s_lcd_last = millis() - LCD_PERIOD_MS;
  actuators_service();
}

void actuators_set_pwm(uint16_t pwm) {
  s_pwm = pwm;
  if (s_motor_on) {
    pwm_write(s_pwm);
  }
}

void actuators_apply_status(MachineStatus status, float confidence) {
  s_conf = confidence;

  if (status == ST_MAINTENANCE) {
    bool new_alarm = (s_status != ST_MAINTENANCE) || (s_mode != MODE_LOCKED);
    s_status = ST_MAINTENANCE;
    s_mode = MODE_LOCKED;
    if (new_alarm) {
      s_buzzer_muted = false;
      s_buzz_last = millis();
      s_buzz_phase = true;
    }
    motor_apply(false);
    return;
  }

  if (s_mode == MODE_LOCKED) {
    // Terkunci: status tidak boleh turun sendiri. Hanya operator (RESTART)
    // yang boleh mengubah keadaan ini.
    return;
  }

  s_status = status;
  if (s_mode != MODE_PROBATION) {
    s_mode = MODE_RUNNING;
  }
  if (!s_motor_on) {
    motor_apply(true);
  }
}

void actuators_mark_no_data() {
  if (s_mode == MODE_LOCKED || s_mode == MODE_PROBATION) return;
  s_status = ST_NO_DATA;
  s_mode = MODE_NO_DATA;
}

bool actuators_ack() {
  if (s_status != ST_MAINTENANCE || s_buzzer_muted) return false;
  s_buzzer_muted = true;
  digitalWrite(PIN_BUZZER, LOW);
  return true;
}

bool actuators_restart() {
  if (s_mode != MODE_LOCKED) return false;
  s_mode = MODE_PROBATION;
  s_probation_start = millis();
  s_buzzer_muted = true;
  s_status = ST_WATCH;
  motor_apply(true);
  return true;
}

void actuators_force_running() {
  s_mode = MODE_RUNNING;
  s_status = ST_HEALTHY;
  s_buzzer_muted = true;
  motor_apply(true);
}

void actuators_force_stop() {
  s_mode = MODE_NO_DATA;
  s_status = ST_NO_DATA;
  motor_apply(false);
}

void actuators_service() {
  uint32_t now = millis();

  if (s_mode == MODE_PROBATION && (now - s_probation_start) >= PROBATION_MS) {
    s_mode = MODE_RUNNING;
  }

  bool locked = (s_mode == MODE_LOCKED);

  // ---- LED ----
  if (locked) {
    digitalWrite(PIN_LED_GREEN, LOW);
    digitalWrite(PIN_LED_RED, HIGH);
  } else {
    switch (s_status) {
      case ST_HEALTHY:
        digitalWrite(PIN_LED_GREEN, HIGH);
        digitalWrite(PIN_LED_RED, LOW);
        break;
      case ST_WATCH:
      case ST_MAINTENANCE:
        digitalWrite(PIN_LED_GREEN, LOW);
        if (now - s_blink_last >= BLINK_MS) {
          s_blink_last = now;
          s_blink_phase = !s_blink_phase;
        }
        digitalWrite(PIN_LED_RED, s_blink_phase ? HIGH : LOW);
        break;
      case ST_NO_DATA:
      default:
        digitalWrite(PIN_LED_GREEN, LOW);
        if (now - s_blink_last >= BLINK_MS * 3) {
          s_blink_last = now;
          s_blink_phase = !s_blink_phase;
        }
        digitalWrite(PIN_LED_RED, s_blink_phase ? HIGH : LOW);
        break;
    }
  }

  // ---- Buzzer ----
  bool should_buzz = locked && !s_buzzer_muted;
  if (should_buzz) {
    if (now - s_buzz_last >= BUZZER_PERIOD_MS) {
      s_buzz_last = now;
      s_buzz_phase = !s_buzz_phase;
    }
    digitalWrite(PIN_BUZZER, s_buzz_phase ? HIGH : LOW);
  } else {
    digitalWrite(PIN_BUZZER, LOW);
    s_buzz_phase = false;
  }

  // ---- LCD ----
  if (s_lcd_dirty && (now - s_lcd_last >= LCD_PERIOD_MS)) {
    s_lcd_last = now;
    s_lcd_dirty = false;
    s_lcd.setCursor(0, 0);
    s_lcd.print(s_l1);
    s_lcd.setCursor(0, 1);
    s_lcd.print(s_l2);
  }
}

void actuators_set_text(const char *line1, const char *line2) {
  pad_copy(line1, s_l1, sizeof(s_l1));
  pad_copy(line2, s_l2, sizeof(s_l2));
  s_lcd_dirty = true;
}

MachineStatus actuators_status() { return s_status; }
RunMode actuators_mode() { return s_mode; }
float actuators_confidence() { return s_conf; }
bool actuators_motor_on() { return s_motor_on; }
bool actuators_locked() { return s_mode == MODE_LOCKED; }

const char *actuators_mode_text() {
  switch (s_mode) {
    case MODE_RUNNING: return "RUNNING";
    case MODE_LOCKED: return "LOCKED";
    case MODE_PROBATION: return "PROBATION";
    case MODE_NO_DATA:
    default: return "NO_DATA";
  }
}

// ==================== MODUL JARINGAN (WiFi + MQTT + NTP) ====================
#include <ArduinoJson.h>
#include <PubSubClient.h>
#include <WiFi.h>
#include <string.h>
#include <sys/time.h>
#include <time.h>

static WiFiClient s_wifi_client;
static PubSubClient s_mqtt(s_wifi_client);

static StatusCallback s_on_status = nullptr;
static CommandCallback s_on_cmd = nullptr;
static ServiceCallback s_on_service = nullptr;

static uint32_t s_retry_at = 0;
static bool s_ntp_started = false;
static bool s_wifi_started = false;

// Satu-satunya tempat pesan masuk diurai. Dua topik:
//   command : {"v":1,"status":"WATCH","confidence":0.71,...}
//             {"v":1,"cmd":"ACK"} / {"v":1,"cmd":"RESTART"}
//   service : Last Will perangkat atau dashboard ({"src":"dashboard",...})
static void on_message(char *topic, uint8_t *payload, unsigned int length) {
  static char buffer[768];
  unsigned int n = length < (sizeof(buffer) - 1) ? length : (sizeof(buffer) - 1);
  memcpy(buffer, payload, n);
  buffer[n] = '\0';

  DynamicJsonDocument doc(768);
  if (deserializeJson(doc, buffer, n) != DeserializationError::Ok) {
    return;
  }

  const bool is_service = (topic != nullptr) && (strcmp(topic, TOPIC_SERVICE) == 0);
  if (is_service) {
    const char *src = doc["src"] | "device";
    const char *status = doc["status"] | "";
    const char *device = doc["device"] | "";
    // Abaikan Last Will milik perangkat ini sendiri.
    if (strcmp(device, DEVICE_ID) == 0) return;
    bool online = !(strcmp(src, "dashboard") == 0 &&
                    strcmp(status, "NO_DATA") == 0);
    if (s_on_service != nullptr) s_on_service(src, online);
    return;
  }

  if (doc.containsKey("status")) {
    const char *status = doc["status"] | "NO_DATA";
    float confidence = doc["confidence"] | 0.0f;
    if (s_on_status != nullptr) s_on_status(status, confidence);
    return;
  }

  if (doc.containsKey("cmd")) {
    const char *cmd = doc["cmd"] | "";
    if (s_on_cmd != nullptr) s_on_cmd(cmd);
  }
}

static bool mqtt_connect() {
  static char will[160];
  snprintf(will, sizeof(will),
           "{\"v\":%d,\"status\":\"NO_DATA\",\"reason\":\"lwt\",\"device\":\"%s\"}",
           SCHEMA_VERSION, DEVICE_ID);

  if (!s_mqtt.connect(DEVICE_ID, TOPIC_SERVICE, 0, false, will)) {
    return false;
  }

  // Status keputusan (QoS 1) + perintah manual (ACK/RESTART) di satu topik.
  // Topik `ack` sudah dihapus sesuai feedback.
  s_mqtt.subscribe(TOPIC_COMMAND, 1);
  // Service: Last Will perangkat/dashboard.
  s_mqtt.subscribe(TOPIC_SERVICE, 0);
  return true;
}

void net_begin(StatusCallback on_status, CommandCallback on_cmd,
               ServiceCallback on_service) {
  s_on_status = on_status;
  s_on_cmd = on_cmd;
  s_on_service = on_service;

  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.persistent(false);

  s_mqtt.setServer(SP_MQTT_HOST, SP_MQTT_PORT);
  s_mqtt.setCallback(on_message);
  s_mqtt.setBufferSize(1024);
  s_mqtt.setKeepAlive(15);

  s_retry_at = 0;
}

void net_loop() {
  uint32_t now = millis();

  if (WiFi.status() != WL_CONNECTED) {
    if (!s_wifi_started || (int32_t)(now - s_retry_at) >= 0) {
      s_retry_at = now + NET_RETRY_MS;
      s_wifi_started = true;
      WiFi.begin(WIFI_SSID, WIFI_PASS);
    }
    return;
  }

  if (!s_ntp_started) {
    configTime(0, 0, NTP_SERVER_1, NTP_SERVER_2);
    s_ntp_started = true;
  }

  if (!s_mqtt.connected()) {
    if ((int32_t)(now - s_retry_at) >= 0) {
      s_retry_at = now + NET_RETRY_MS;
      mqtt_connect();
    }
    return;
  }

  s_mqtt.loop();
}

bool net_connected() { return WiFi.status() == WL_CONNECTED && s_mqtt.connected(); }

bool net_publish_telemetry(const char *json) {
  if (json == nullptr || !s_mqtt.connected()) return false;
  return s_mqtt.publish(TOPIC_TELEMETRY, json, false);
}

int net_rssi() {
  if (WiFi.status() != WL_CONNECTED) return 0;
  return WiFi.RSSI();
}

bool net_time_synced() {
  return time(nullptr) > 1700000000;  // setelah Nov 2023
}

// ==================== MODUL TELEMETRI (JSON) ====================
#include <stdio.h>

int telemetry_json(char *out, size_t len, int schema_version, const char *device,
                   const char *session, const Telemetry &t) {
  if (out == nullptr || len == 0) return -1;
  if (device == nullptr) device = "?";
  if (session == nullptr) session = "?";
  const char *mode = (t.mode != nullptr) ? t.mode : "NO_DATA";

  // `timestamp` selalu ada. Epoch dan uptime memakai bentuk angka yang sama
  // (detik.milidetik) sehingga schema cukup memeriksa "angka finite".
  char stamp[32];
  snprintf(stamp, sizeof(stamp), "%ld.%03ld", t.ts_sec, t.ts_ms);

  int written = snprintf(
      out, len,
      "{\"v\":%d,\"device\":\"%s\",\"session_id\":\"%s\",\"timestamp\":%s,"
      "\"pwm\":%u,"
      "\"rms_x\":%.4f,\"p2p_x\":%.4f,\"kurt_x\":%.4f,\"crest_x\":%.4f,"
      "\"rms_y\":%.4f,\"p2p_y\":%.4f,\"kurt_y\":%.4f,\"crest_y\":%.4f,"
      "\"rms_z\":%.4f,\"p2p_z\":%.4f,\"kurt_z\":%.4f,\"crest_z\":%.4f,"
      "\"temp\":%.2f,\"hum\":%.2f,\"dht_ok\":%s,\"samples\":%u,"
      "\"locked\":%s,\"mode\":\"%s\"}",
      schema_version, device, session, stamp, t.pwm,
      t.rms[0], t.p2p[0], t.kurt[0], t.crest[0],
      t.rms[1], t.p2p[1], t.kurt[1], t.crest[1],
      t.rms[2], t.p2p[2], t.kurt[2], t.crest[2],
      t.temp, t.hum, t.dht_ok ? "true" : "false", t.samples,
      t.locked ? "true" : "false", mode);

  if (written <= 0 || (size_t)written >= len) return -1;
  return written;
}

// ==================== APLIKASI (state, serial, tombol, setup/loop) ====================
// ============================================================
// SeismoPulse v3 - firmware ESP32
//
// Tugas firmware HANYA: mengukur, mengirim fitur, mengeksekusi
// keputusan. Tidak ada ambang batas di sini. Status datang dari
// service inference lewat MQTT (atau serial saat mode USB).
//
// Fase koleksi: motor langsung berputar saat boot (PWM 200), sehingga
// dashboard bisa merekam CSV berlabel tanpa mengirim command apa pun.
// ============================================================
#include <ArduinoJson.h>
#include <math.h>
#include <stdio.h>
#include <string.h>
#include <sys/time.h>
#include <time.h>

// ---------- pewaktu ----------
static uint32_t s_last_sample_us = 0;
static uint32_t s_window_start = 0;

// ---------- watchdog command ----------
static uint32_t s_last_command = 0;
static bool s_have_command = false;

// ---------- operasi ----------
static uint16_t s_motor_pwm = MOTOR_PWM_DEFAULT;
static char s_session[16] = SESSION_ID;
static bool s_dashboard_online = true;

// ---------- telemetri saat terkunci (F9) ----------
static bool s_locked_frame_sent = false;

// ---------- DHT terakhir yang valid ----------
static float s_last_temp = 0.0f;
static float s_last_hum = 0.0f;
static bool s_dht_seen = false;

// ---------- tombol ----------
static bool s_btn_prev = false;
static uint32_t s_btn_change = 0;
static uint32_t s_btn_press_at = 0;
static bool s_btn_long_done = false;

// ---------- diagnostik ----------
static uint32_t s_windows = 0;
static uint32_t s_publish_ok = 0;
static uint32_t s_serial_bad = 0;
static uint32_t s_status_rx = 0;

// ============================================================
// util kecil
// ============================================================
static bool equals_ci(const char *a, const char *b) {
  if (a == nullptr || b == nullptr) return false;
  while (*a && *b) {
    char ca = (*a >= 'a' && *a <= 'z') ? (char)(*a - 32) : *a;
    char cb = (*b >= 'a' && *b <= 'z') ? (char)(*b - 32) : *b;
    if (ca != cb) return false;
    a++;
    b++;
  }
  return *a == '\0' && *b == '\0';
}

static MachineStatus parse_status(const char *text) {
  if (equals_ci(text, "HEALTHY")) return ST_HEALTHY;
  if (equals_ci(text, "WATCH")) return ST_WATCH;
  if (equals_ci(text, "MAINTENANCE")) return ST_MAINTENANCE;
  return ST_NO_DATA;
}

static const char *status_text(MachineStatus st) {
  switch (st) {
    case ST_HEALTHY: return "HEALTHY";
    case ST_WATCH: return "WATCH";
    case ST_MAINTENANCE: return "MAINT";
    case ST_NO_DATA:
    default: return "NO DATA";
  }
}

static void set_session(const char *value) {
  if (value == nullptr || value[0] == '\0') return;
  size_t i = 0;
  while (value[i] != '\0' && i < sizeof(s_session) - 1) {
    s_session[i] = value[i];
    i++;
  }
  s_session[i] = '\0';
  Serial.printf("#DBG session=%s\n", s_session);
}

// ============================================================
// callback dari jaringan / serial
// ============================================================
static void on_status(const char *status, float confidence) {
  s_last_command = millis();
  s_have_command = true;
  s_status_rx++;
  actuators_apply_status(parse_status(status), confidence);
}

static void on_command(const char *cmd) {
  if (equals_ci(cmd, "ACK")) {
    bool muted = actuators_ack();
    Serial.printf("#DBG ACK %s\n", muted ? "diterima" : "diabaikan");
  } else if (equals_ci(cmd, "RESTART")) {
    bool unlocked = actuators_restart();
    Serial.printf("#DBG RESTART %s\n", unlocked ? "motor dihidupkan" : "diabaikan");
  } else if (equals_ci(cmd, "RUN")) {
    // Alias lama. `RESTART` adalah perintah resmi Stage 3.
    bool unlocked = actuators_restart();
    Serial.printf("#DBG RUN(alias) %s\n", unlocked ? "motor dihidupkan" : "diabaikan");
  } else {
    Serial.printf("#DBG cmd tak dikenal: %s\n", cmd == nullptr ? "?" : cmd);
  }
}

static void on_service(const char *src, bool online) {
  if (equals_ci(src, "dashboard")) {
    s_dashboard_online = online;
    Serial.printf("#DBG dashboard %s\n", online ? "online" : "offline");
  }
}

// ============================================================
// input serial (USB) - dipakai tools/serial_bridge.py
//   S H02   -> ganti session_id
//   P 200   -> ganti PWM motor
//   ACK / RESTART / {"cmd":"RESTART"}
// ============================================================
static void handle_serial_line(const char *text) {
  if (equals_ci(text, "ACK")) { on_command("ACK"); return; }
  if (equals_ci(text, "RESTART")) { on_command("RESTART"); return; }
  if (equals_ci(text, "RUN")) { on_command("RUN"); return; }

  if ((text[0] == 'S' || text[0] == 's') && (text[1] == ' ' || text[1] == '\t')) {
    const char *value = text + 2;
    while (*value == ' ' || *value == '\t') value++;
    set_session(value);
    return;
  }
  if ((text[0] == 'P' || text[0] == 'p') && (text[1] == ' ' || text[1] == '\t')) {
    int pwm = atoi(text + 2);
    if (pwm >= 0 && pwm <= 255) {
      s_motor_pwm = (uint16_t)pwm;
      actuators_set_pwm(s_motor_pwm);
      Serial.printf("#DBG pwm=%u\n", (unsigned)s_motor_pwm);
    } else {
      Serial.println("#DBG pwm di luar 0..255");
    }
    return;
  }

  if (text[0] != '{') return;

  StaticJsonDocument<256> doc;
  if (deserializeJson(doc, text) != DeserializationError::Ok) {
    s_serial_bad++;
    return;
  }
  if (doc.containsKey("session_id")) {
    set_session(doc["session_id"] | "");
    return;
  }
  if (doc.containsKey("pwm")) {
    int pwm = doc["pwm"] | -1;
    if (pwm >= 0 && pwm <= 255) {
      s_motor_pwm = (uint16_t)pwm;
      actuators_set_pwm(s_motor_pwm);
    }
    return;
  }
  if (doc.containsKey("cmd")) {
    on_command(doc["cmd"] | "");
  } else if (doc.containsKey("status")) {
    on_status(doc["status"] | "NO_DATA", doc["confidence"] | 0.0f);
  }
}

static void serial_poll() {
  static char line[256];
  static size_t len = 0;
  while (Serial.available() > 0) {
    int value = Serial.read();
    if (value < 0) break;
    char c = (char)value;
    if (c == '\n' || c == '\r') {
      if (len > 0) {
        line[len] = '\0';
        handle_serial_line(line);
        len = 0;
      }
      continue;
    }
    if (len < sizeof(line) - 1) {
      line[len++] = c;
    } else {
      len = 0;  // buang baris kepanjangan
      s_serial_bad++;
    }
  }
}

// ============================================================
// tombol: tekan pendek = ACK, tahan 2 detik = RESTART
// ============================================================
static void poll_button() {
  bool down = (digitalRead(PIN_BTN) == LOW);
  uint32_t now = millis();

  if (down != s_btn_prev) {
    if ((uint32_t)(now - s_btn_change) < DEBOUNCE_MS) return;
    s_btn_change = now;
    s_btn_prev = down;

    if (down) {
      s_btn_press_at = now;
      s_btn_long_done = false;
    } else if (!s_btn_long_done &&
               (uint32_t)(now - s_btn_press_at) < PRESS_LONG_MS) {
      on_command("ACK");
    }
  }

  if (down && !s_btn_long_done &&
      (uint32_t)(now - s_btn_press_at) >= PRESS_LONG_MS) {
    s_btn_long_done = true;
    on_command("RESTART");
  }
}

// ============================================================
// telemetri
// ============================================================
static void read_dht() {
  float temp = 0.0f;
  float hum = 0.0f;
  if (sensors_dht(&temp, &hum)) {
    s_last_temp = temp;
    s_last_hum = hum;
    s_dht_seen = true;
  }
}

static void send_line(const char *json) {
  Serial.print(json);
  Serial.print('\n');
  if (net_publish_telemetry(json)) {
    s_publish_ok++;
  }
}

static void publish_window(const WindowFeatures &f) {
  Telemetry t;

  for (int i = 0; i < 3; i++) {
    t.rms[i] = f.rms[i];
    t.p2p[i] = f.peak2peak[i];
    t.kurt[i] = f.kurtosis[i];
    t.crest[i] = f.crest[i];
  }
  t.temp = s_dht_seen ? s_last_temp : 0.0f;
  t.hum = s_dht_seen ? s_last_hum : 0.0f;
  t.pwm = s_motor_pwm;
  t.samples = f.samples;
  t.dht_ok = s_dht_seen;
  t.locked = actuators_locked();
  t.mode = actuators_mode_text();

  // `timestamp` SELALU dikirim. Epoch bila NTP sinkron, kalau tidak uptime.
  t.time_is_epoch = net_time_synced();
  if (t.time_is_epoch) {
    struct timeval tv;
    gettimeofday(&tv, nullptr);
    t.ts_sec = (long)tv.tv_sec;
    t.ts_ms = (long)(tv.tv_usec / 1000);
  } else {
    t.ts_sec = (long)(millis() / 1000UL);
    t.ts_ms = (long)(millis() % 1000UL);
  }

  char json[768];
  if (telemetry_json(json, sizeof(json), SCHEMA_VERSION, DEVICE_ID, s_session,
                     t) < 0) {
    Serial.println("#DBG gagal menyusun JSON");
    return;
  }
  send_line(json);
}

static void refresh_lcd(const WindowFeatures &f) {
  char l1[17];
  char l2[17];
  RunMode mode = actuators_mode();

  if (!s_dashboard_online && mode != MODE_LOCKED) {
    snprintf(l1, sizeof(l1), "NO DASHBOARD");
    snprintf(l2, sizeof(l2), "rms=%.3f g", f.rms[0]);
  } else if (mode == MODE_LOCKED) {
    snprintf(l1, sizeof(l1), "MAINTENANCE");
    snprintf(l2, sizeof(l2), "RESTART 2 dtk");
  } else if (mode == MODE_PROBATION) {
    snprintf(l1, sizeof(l1), "PROBATION");
    snprintf(l2, sizeof(l2), "rms=%.3f g", f.rms[0]);
  } else if (mode == MODE_NO_DATA) {
    snprintf(l1, sizeof(l1), "NO DATA");
    snprintf(l2, sizeof(l2), "tunggu service");
  } else {
    snprintf(l1, sizeof(l1), "%s %.2f", status_text(actuators_status()),
             actuators_confidence());
    snprintf(l2, sizeof(l2), "rms=%.3f T=%.0fC", f.rms[0], s_last_temp);
  }
  actuators_set_text(l1, l2);
}

// ============================================================
// setup / loop
// ============================================================
void setup() {
  Serial.begin(115200);
  Serial.setTimeout(50);
  delay(200);
  Serial.println("#DBG seismopulse v3 boot");

  pinMode(PIN_BTN, INPUT_PULLUP);

  actuators_begin();
  features_begin();

  if (!sensors_begin()) {
    Serial.println("#DBG MPU6050 TIDAK TERDETEKSI");
    actuators_set_text("MPU6050 ?", "cek wiring I2C");
    // Jangan mengirim fitur palsu. Berhenti dengan LED merah cepat.
    for (;;) {
      digitalWrite(PIN_LED_RED, HIGH);
      delay(120);
      digitalWrite(PIN_LED_RED, LOW);
      delay(120);
    }
  }

  s_motor_pwm = MOTOR_PWM_DEFAULT;
  actuators_set_pwm(s_motor_pwm);
  actuators_set_text("BOOT", "hubung wifi...");

  Serial.printf("#DBG pwm=%u session=%s\n", (unsigned)s_motor_pwm, s_session);

  net_begin(on_status, on_command, on_service);

  s_last_sample_us = micros();
  s_window_start = millis();
}

void loop() {
  net_loop();
  poll_button();
  serial_poll();
  actuators_service();

  // Watchdog: service inference berhenti mengirim status.
  // Motor dibiarkan di keadaan terakhir; firmware tidak menebak.
  if (s_have_command && (uint32_t)(millis() - s_last_command) > CMD_TIMEOUT_MS) {
    s_have_command = false;
    actuators_mark_no_data();
    Serial.println("#DBG command timeout");
  }

  // Sampling 200 Hz, non-blocking.
  if ((uint32_t)(micros() - s_last_sample_us) >= SAMPLE_PERIOD_US) {
    s_last_sample_us += SAMPLE_PERIOD_US;
    float ax = 0.0f, ay = 0.0f, az = 0.0f;
    if (sensors_read_accel(&ax, &ay, &az)) {
      features_accumulate(ax, ay, az);
    }
  }

  // Tutup jendela tiap 2 detik.
  if ((uint32_t)(millis() - s_window_start) >= WINDOW_MS) {
    s_window_start += WINDOW_MS;

    WindowFeatures f = features_close();
    if (f.valid) {
      read_dht();
      refresh_lcd(f);
      s_windows++;

      // F9: saat masuk LOCKED, kirim SATU frame terakhir dengan locked:true
      // (dashboard butuh tahu kondisi kunci), lalu hentikan telemetry.
      // Telemetry hidup lagi saat RESTART -> PROBATION.
      bool locked = actuators_locked();
      bool send_now = true;
      if (locked) {
        send_now = !s_locked_frame_sent;
        s_locked_frame_sent = true;
      } else {
        s_locked_frame_sent = false;
      }
      if (send_now) publish_window(f);

      if ((s_windows % 30) == 0) {
        Serial.printf("#DBG win=%lu pub=%lu stat=%lu bad=%lu rssi=%d\n",
                      (unsigned long)s_windows, (unsigned long)s_publish_ok,
                      (unsigned long)s_status_rx, (unsigned long)s_serial_bad,
                      net_rssi());
      }
    }
  }
}
