#include "features.h"

#include <math.h>

#include "config.h"

// Akumulator per sumbu. Momen dihitung dari jumlah pangkat 1..4 sehingga
// tidak perlu menyimpan seluruh sampel di RAM (200 Hz x 2 detik).
static double s_sum[3] = {0.0, 0.0, 0.0};
static double s_sum2[3] = {0.0, 0.0, 0.0};
static double s_sum3[3] = {0.0, 0.0, 0.0};
static double s_sum4[3] = {0.0, 0.0, 0.0};
static float s_min[3] = {0.0f, 0.0f, 0.0f};
static float s_max[3] = {0.0f, 0.0f, 0.0f};
static uint16_t s_samples = 0;

void features_begin() { features_reset(); }

void features_reset() {
  for (int i = 0; i < 3; i++) {
    s_sum[i] = 0.0;
    s_sum2[i] = 0.0;
    s_sum3[i] = 0.0;
    s_sum4[i] = 0.0;
    s_min[i] = 0.0f;
    s_max[i] = 0.0f;
  }
  s_samples = 0;
}

void features_accumulate(float ax, float ay, float az) {
  const float value[3] = {ax, ay, az};
  for (int i = 0; i < 3; i++) {
    const double v = (double)value[i];
    const double v2 = v * v;
    s_sum[i] += v;
    s_sum2[i] += v2;
    s_sum3[i] += v2 * v;
    s_sum4[i] += v2 * v2;
    if (s_samples == 0 || value[i] < s_min[i]) s_min[i] = value[i];
    if (s_samples == 0 || value[i] > s_max[i]) s_max[i] = value[i];
  }
  if (s_samples < 60000) s_samples++;
}

WindowFeatures features_close() {
  WindowFeatures out;
  out.samples = s_samples;
  out.valid = s_samples > 0;
  out.temp = NAN;
  out.hum = NAN;

  for (int i = 0; i < 3; i++) {
    out.rms[i] = 0.0f;
    out.peak2peak[i] = 0.0f;
    out.kurtosis[i] = 0.0f;
    out.crest[i] = 0.0f;
  }
  if (s_samples == 0) return out;

  const double n = (double)s_samples;
  for (int i = 0; i < 3; i++) {
    const double m1 = s_sum[i] / n;                 // mean
    const double m2 = s_sum2[i] / n - m1 * m1;      // varian (komponen AC)
    const double m3 = s_sum3[i] / n
                      - 3.0 * m1 * (s_sum2[i] / n)
                      + 2.0 * m1 * m1 * m1;
    const double m4 = s_sum4[i] / n
                      - 4.0 * m1 * (s_sum3[i] / n)
                      + 6.0 * m1 * m1 * (s_sum2[i] / n)
                      - 3.0 * m1 * m1 * m1 * m1;

    // RMS komponen AC.
    const double rms = (m2 > 0.0) ? sqrt(m2) : 0.0;
    out.rms[i] = (float)rms;

    // Peak-to-peak sampel mentah (max - min).
    out.peak2peak[i] = s_max[i] - s_min[i];

    // Kurtosis Pearson (tanpa -3): m4 / m2^2.
    if (m2 > 1e-12) {
      out.kurtosis[i] = (float)(m4 / (m2 * m2));
    } else {
      out.kurtosis[i] = 0.0f;
    }

    // Crest factor = puncak komponen AC / RMS komponen AC.
    const float dev_up = fabsf(s_max[i] - (float)m1);
    const float dev_down = fabsf((float)m1 - s_min[i]);
    const float peak_ac = dev_up > dev_down ? dev_up : dev_down;
    out.crest[i] = (rms > 1e-6) ? (float)((double)peak_ac / rms) : 0.0f;
  }

  features_reset();
  return out;
}
