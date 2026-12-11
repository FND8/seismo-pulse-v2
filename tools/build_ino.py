#!/usr/bin/env python3
"""Gabungkan firmware/src menjadi satu sketch Arduino IDE.

Sumber kebenaran tetap firmware/src/*.cpp/*.h (diuji PlatformIO + host).
Skrip ini hanya menyalin isi modul, membuang include lokal dan pragma,
lalu menulis SeismoPulse/SeismoPulse.ino dan salinan root SeismoPulse.ino.
"""
import io
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "firmware", "src")
INCLUDE = os.path.join(ROOT, "firmware", "include")


def read(path):
    with io.open(path, encoding="utf-8") as handle:
        return handle.read()


def strip(lines):
    out = []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith('#include "'):
            continue
        if stripped.startswith("#pragma once"):
            continue
        if stripped in ("#include <Arduino.h>", "#include <Preferences.h>"):
            continue
        out.append(line)
    # rapikan baris kosong beruntun
    text = "\n".join(out)
    while "\n\n\n" in text:
        text = text.replace("\n\n\n", "\n\n")
    return text.strip()


def module(path):
    return strip(read(path).splitlines())


config = module(os.path.join(INCLUDE, "config.h"))
cut = config.find("// ---------- WiFi ----------")
if cut > 0:
    config = config[:cut].rstrip()

types = []
for name in ("features.h", "telemetry.h", "actuators.h", "net.h"):
    types.append(module(os.path.join(SRC, name)))
types_text = "\n\n".join(types)

modules = [
    ("MODUL SENSOR (MPU6050 + DHT22)", module(os.path.join(SRC, "sensors.cpp"))),
    ("MODUL FITUR (12 fitur getaran)", module(os.path.join(SRC, "features.cpp"))),
    ("MODUL AKTUATOR (LED/Buzzer/Motor/LCD)", module(os.path.join(SRC, "actuators.cpp"))),
    ("MODUL JARINGAN (WiFi + MQTT + NTP)", module(os.path.join(SRC, "net.cpp"))),
    ("MODUL TELEMETRI (JSON)", module(os.path.join(SRC, "telemetry.cpp"))),
    ("APLIKASI (state, serial, tombol, setup/loop)", module(os.path.join(SRC, "main.cpp"))),
]

HEADER = """// ============================================================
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
"""

WIFI_BLOCK = """
// ---------- WiFi (dari secrets.h bila ada) ----------
#if __has_include("secrets.h")
#include "secrets.h"
#else
#define WIFI_SSID "Wokwi-GUEST"
#define WIFI_PASS ""
#endif
"""

parts = [HEADER, WIFI_BLOCK, "\n// ==================== KONFIGURASI ====================\n" + config]
parts.append("\n// ==================== TIPE & PROTOTIPE ====================\n" + types_text)
for title, body in modules:
    parts.append("\n// ==================== %s ====================\n" % title + body)

text = "\n".join(parts).rstrip() + "\n"

targets = [
    os.path.join(ROOT, "SeismoPulse", "SeismoPulse.ino"),
    os.path.join(ROOT, "SeismoPulse.ino"),
]
for path in targets:
    with io.open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    print("wrote %s (%d baris)" % (path, text.count("\n")))
