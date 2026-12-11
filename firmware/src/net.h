#pragma once
#include <Arduino.h>

typedef void (*StatusCallback)(const char *status, float confidence);
typedef void (*CommandCallback)(const char *command);
// Dipanggil saat topik `service` menerima pesan dari proses lain
// (mis. Last Will dashboard). `online=false` berarti dashboard mati.
typedef void (*ServiceCallback)(const char *src, bool online);

void net_begin(StatusCallback on_status, CommandCallback on_cmd,
               ServiceCallback on_service);
void net_loop();
bool net_connected();
bool net_publish_telemetry(const char *json);
int net_rssi();

// true bila NTP sudah memberi waktu epoch. Bila false, firmware mengirim
// `timestamp` berisi millis()/1000 (uptime detik).
bool net_time_synced();
