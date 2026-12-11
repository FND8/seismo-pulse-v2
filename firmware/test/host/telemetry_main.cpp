// Uji penyusun JSON telemetri di host. Keluarannya divalidasi
// terhadap schema.py yang sama dengan yang dipakai app.py.
#include <stdio.h>
#include <string.h>

#include "telemetry.h"

static void emit(const char *label, const Telemetry &t) {
  char buffer[768];
  int written = telemetry_json(buffer, sizeof(buffer), 1, "sp-esp32-samsul",
                               "H02", t);
  printf("%s\t%d\t%s\n", label, written,
         written > 0 ? buffer : "(gagal)");
}

int main() {
  Telemetry base;
  base.rms[0] = 0.1832f; base.rms[1] = 0.1741f; base.rms[2] = 0.1905f;
  base.p2p[0] = 0.7200f; base.p2p[1] = 0.6900f; base.p2p[2] = 0.7450f;
  base.kurt[0] = 2.51f; base.kurt[1] = 2.47f; base.kurt[2] = 2.60f;
  base.crest[0] = 1.92f; base.crest[1] = 1.88f; base.crest[2] = 1.95f;
  base.temp = 29.50f;
  base.hum = 61.25f;
  base.pwm = 200;
  base.samples = 398;
  base.dht_ok = true;
  base.locked = false;
  base.mode = "RUNNING";
  base.time_is_epoch = true;
  base.ts_sec = 1765363200L;
  base.ts_ms = 123;

  emit("normal", base);

  // NTP belum sinkron: timestamp tetap ada, berisi uptime detik.
  Telemetry uptime = base;
  uptime.time_is_epoch = false;
  uptime.ts_sec = 42;
  uptime.ts_ms = 500;
  emit("uptime", uptime);

  // DHT gagal.
  Telemetry no_dht = base;
  no_dht.dht_ok = false;
  no_dht.temp = 0.0f;
  no_dht.hum = 0.0f;
  emit("dht_gagal", no_dht);

  // Getaran tinggi (bukan uji model, hanya bentuk payload).
  Telemetry high = base;
  high.rms[0] = 0.3412f; high.rms[1] = 0.3300f; high.rms[2] = 0.3520f;
  high.p2p[0] = 1.4010f; high.p2p[1] = 1.3800f; high.p2p[2] = 1.4220f;
  high.kurt[0] = 5.12f; high.kurt[1] = 4.98f; high.kurt[2] = 5.30f;
  high.crest[0] = 3.10f; high.crest[1] = 3.02f; high.crest[2] = 3.18f;
  emit("tinggi", high);

  // Frame terakhir saat motor terkunci (F9).
  Telemetry locked = base;
  locked.locked = true;
  locked.mode = "LOCKED";
  locked.pwm = 200;
  locked.rms[0] = 0.0010f; locked.rms[1] = 0.0010f; locked.rms[2] = 0.0010f;
  emit("locked", locked);

  // Test buffer kecil: harus ditolak, bukan terpotong.
  char small[32];
  int rejected = telemetry_json(small, sizeof(small), 1, "d", "s", base);
  printf("buffer_kecil\t%d\t%s\n", rejected,
         rejected < 0 ? "(ditolak, benar)" : small);

  return 0;
}
