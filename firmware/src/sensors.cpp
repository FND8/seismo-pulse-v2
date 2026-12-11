#include "sensors.h"

#include <DHT.h>
#include <Wire.h>
#include <math.h>

#include "config.h"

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
