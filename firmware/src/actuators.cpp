#include "actuators.h"

#include <LiquidCrystal_I2C.h>
#include <Wire.h>

#include "config.h"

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
