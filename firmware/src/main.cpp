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
#include <Arduino.h>
#include <ArduinoJson.h>
#include <math.h>
#include <stdio.h>
#include <string.h>
#include <sys/time.h>
#include <time.h>

#include "actuators.h"
#include "config.h"
#include "features.h"
#include "net.h"
#include "sensors.h"
#include "telemetry.h"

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
