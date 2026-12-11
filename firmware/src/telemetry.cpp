#include "telemetry.h"

#include <stdio.h>

int telemetry_json(char *out, size_t len, int schema_version, const char *device,
                   const char *session, const Telemetry &t) {
  if (out == nullptr || len == 0) return -1;
  if (device == nullptr) device = "?";
  if (session == nullptr) session = "?";
  const char *mode = (t.mode != nullptr) ? t.mode : "NO_DATA";

  // `timestamp` selalu ada. Epoch dan uptime memakai bentuk angka yang sama
  // (detik.milidetik) sehingga schema cukup memeriksa "angka finite".
  char stamp[32];
  snprintf(stamp, sizeof(stamp), "%ld.%03ld", t.ts_sec, t.ts_ms);

  int written = snprintf(
      out, len,
      "{\"v\":%d,\"device\":\"%s\",\"session_id\":\"%s\",\"timestamp\":%s,"
      "\"pwm\":%u,"
      "\"rms_x\":%.4f,\"p2p_x\":%.4f,\"kurt_x\":%.4f,\"crest_x\":%.4f,"
      "\"rms_y\":%.4f,\"p2p_y\":%.4f,\"kurt_y\":%.4f,\"crest_y\":%.4f,"
      "\"rms_z\":%.4f,\"p2p_z\":%.4f,\"kurt_z\":%.4f,\"crest_z\":%.4f,"
      "\"temp\":%.2f,\"hum\":%.2f,\"dht_ok\":%s,\"samples\":%u,"
      "\"locked\":%s,\"mode\":\"%s\"}",
      schema_version, device, session, stamp, t.pwm,
      t.rms[0], t.p2p[0], t.kurt[0], t.crest[0],
      t.rms[1], t.p2p[1], t.kurt[1], t.crest[1],
      t.rms[2], t.p2p[2], t.kurt[2], t.crest[2],
      t.temp, t.hum, t.dht_ok ? "true" : "false", t.samples,
      t.locked ? "true" : "false", mode);

  if (written <= 0 || (size_t)written >= len) return -1;
  return written;
}
