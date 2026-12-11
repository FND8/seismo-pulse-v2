#pragma once
#include <Arduino.h>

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

// ---------- WiFi ----------
// Simpan kredensial di include/secrets.h (tidak di-commit).
#if __has_include("secrets.h")
#include "secrets.h"
#else
#define WIFI_SSID "Wokwi-GUEST"
#define WIFI_PASS ""
#endif
