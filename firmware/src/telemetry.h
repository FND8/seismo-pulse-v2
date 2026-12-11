#pragma once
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
