#pragma once
#include <Arduino.h>

bool sensors_begin();
bool sensors_mpu_ok();

// Pembacaan akselerasi dalam g. Cepat (~0,4 ms), aman dipanggil 200 Hz.
bool sensors_read_accel(float *ax, float *ay, float *az);

// Nilai DHT22 terakhir dari task terpisah (core 0). Tidak memblokir.
// Mengembalikan false bila belum pernah berhasil dibaca.
bool sensors_dht(float *temp, float *hum);
