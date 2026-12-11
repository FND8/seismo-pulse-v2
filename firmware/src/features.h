#pragma once
#include <Arduino.h>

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
