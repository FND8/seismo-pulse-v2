// Uji logika state machine aktuator di host, memakai mock Arduino.
// Bukan firmware: hanya menguji perilaku safety (lock, ACK, PROBATION).
#include <Arduino.h>
#include <LiquidCrystal_I2C.h>
#include <stdio.h>
#include <string.h>

#include "actuators.h"
#include "config.h"

static int g_pass = 0;
static int g_fail = 0;

static void check(const char *name, bool ok, const char *detail = "") {
  printf("%s | %-55s | %s\n", ok ? "PASS" : "FAIL", name, detail);
  if (ok) {
    g_pass++;
  } else {
    g_fail++;
  }
}

static bool lcd_starts_with(int row, const char *text) {
  return strncmp(mock_lcd_row[row], text, strlen(text)) == 0;
}

int main() {
  mock_reset();
  actuators_begin();

  // F4: motor langsung berputar saat boot supaya mode koleksi tidak
  // membutuhkan command apa pun.
  check("boot: motor menyala", actuators_motor_on());
  check("boot: status NO_DATA", actuators_status() == ST_NO_DATA);
  check("boot: mode RUNNING", actuators_mode() == MODE_RUNNING);
  check("boot: PWM 200", mock_duty(LEDC_CHANNEL) == 200);
  check("boot: LCD BOOT", lcd_starts_with(0, "BOOT"));

  // ---------- HEALTHY ----------
  actuators_apply_status(ST_HEALTHY, 0.91f);
  actuators_service();
  check("HEALTHY: mode RUNNING", actuators_mode() == MODE_RUNNING);
  check("HEALTHY: motor menyala", actuators_motor_on());
  check("HEALTHY: PWM 200", mock_duty(LEDC_CHANNEL) == 200);
  check("HEALTHY: LED hijau ON", mock_pin(PIN_LED_GREEN) == HIGH);
  check("HEALTHY: LED merah OFF", mock_pin(PIN_LED_RED) == LOW);
  check("HEALTHY: buzzer diam", mock_pin(PIN_BUZZER) == LOW);

  // ---------- WATCH ----------
  actuators_apply_status(ST_WATCH, 0.70f);
  actuators_service();
  check("WATCH: motor tetap menyala", actuators_motor_on());
  check("WATCH: LED hijau OFF", mock_pin(PIN_LED_GREEN) == LOW);
  mock_advance(BLINK_MS);
  actuators_service();
  uint8_t blink_a = mock_pin(PIN_LED_RED);
  mock_advance(BLINK_MS);
  actuators_service();
  uint8_t blink_b = mock_pin(PIN_LED_RED);
  check("WATCH: LED merah berkedip", blink_a != blink_b);

  // ---------- MAINTENANCE ----------
  actuators_apply_status(ST_MAINTENANCE, 0.88f);
  actuators_service();
  check("MAINT: motor berhenti", !actuators_motor_on());
  check("MAINT: duty PWM 0", mock_duty(LEDC_CHANNEL) == 0);
  check("MAINT: mode LOCKED", actuators_mode() == MODE_LOCKED);
  check("MAINT: locked() true", actuators_locked());
  check("MAINT: LED merah ON tetap", mock_pin(PIN_LED_RED) == HIGH);
  check("MAINT: buzzer berbunyi", mock_pin(PIN_BUZZER) == HIGH);

  // ---------- ACK ----------
  bool acked = actuators_ack();
  actuators_service();
  check("ACK: diterima", acked);
  check("ACK: buzzer diam", mock_pin(PIN_BUZZER) == LOW);
  check("ACK: motor tetap mati", !actuators_motor_on());
  check("ACK: status tetap MAINTENANCE", actuators_status() == ST_MAINTENANCE);
  check("ACK: kedua kali ditolak", !actuators_ack());

  actuators_apply_status(ST_MAINTENANCE, 0.90f);
  actuators_service();
  check("ACK: MAINTENANCE berulang tetap senyap", mock_pin(PIN_BUZZER) == LOW);

  // ---------- LOCKED menolak pemulihan otomatis ----------
  actuators_apply_status(ST_HEALTHY, 0.95f);
  actuators_service();
  check("LOCKED: HEALTHY tidak membuka kunci", actuators_mode() == MODE_LOCKED);
  check("LOCKED: motor tetap mati", !actuators_motor_on());
  check("LOCKED: status tidak turun", actuators_status() == ST_MAINTENANCE);

  actuators_mark_no_data();
  check("LOCKED: watchdog tidak mengubah state",
        actuators_mode() == MODE_LOCKED && actuators_status() == ST_MAINTENANCE);

  // ---------- RESTART -> PROBATION ----------
  bool restarted = actuators_restart();
  actuators_service();
  check("RESTART: kunci dilepas", restarted && actuators_mode() == MODE_PROBATION);
  check("RESTART: motor menyala", actuators_motor_on());
  check("RESTART: buzzer diam", mock_pin(PIN_BUZZER) == LOW);

  actuators_apply_status(ST_MAINTENANCE, 0.90f);
  actuators_service();
  check("PROBATION: MAINTENANCE mengunci ulang",
        actuators_mode() == MODE_LOCKED && !actuators_motor_on());
  check("PROBATION: alarm baru berbunyi", mock_pin(PIN_BUZZER) == HIGH);

  // ---------- PROBATION pulih ----------
  actuators_restart();
  actuators_apply_status(ST_HEALTHY, 0.93f);
  actuators_service();
  check("PROBATION: masih masa uji", actuators_mode() == MODE_PROBATION);
  mock_advance(PROBATION_MS + 100);
  actuators_service();
  check("PROBATION: selesai -> RUNNING", actuators_mode() == MODE_RUNNING);
  check("PROBATION: motor tetap menyala", actuators_motor_on());

  // ---------- watchdog saat berjalan ----------
  actuators_mark_no_data();
  check("RUNNING: watchdog -> NO_DATA",
        actuators_mode() == MODE_NO_DATA && actuators_status() == ST_NO_DATA);
  actuators_apply_status(ST_HEALTHY, 0.9f);
  check("NO_DATA: command berikutnya memulihkan", actuators_motor_on());

  // ---------- LCD ----------
  actuators_set_text("MAINTENANCE", "RESTART 2 dtk");
  mock_advance(LCD_PERIOD_MS + 100);
  actuators_service();
  check("LCD: baris 1", lcd_starts_with(0, "MAINTENANCE"));
  check("LCD: baris 2", lcd_starts_with(1, "RESTART 2 dtk"));

  printf("\nLulus %d/%d\n", g_pass, g_pass + g_fail);
  return g_fail == 0 ? 0 : 1;
}
