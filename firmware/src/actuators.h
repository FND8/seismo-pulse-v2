#pragma once
#include <Arduino.h>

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
