#include "net.h"

#include <ArduinoJson.h>
#include <PubSubClient.h>
#include <WiFi.h>
#include <string.h>
#include <sys/time.h>
#include <time.h>

#include "config.h"

static WiFiClient s_wifi_client;
static PubSubClient s_mqtt(s_wifi_client);

static StatusCallback s_on_status = nullptr;
static CommandCallback s_on_cmd = nullptr;
static ServiceCallback s_on_service = nullptr;

static uint32_t s_retry_at = 0;
static bool s_ntp_started = false;
static bool s_wifi_started = false;

// Satu-satunya tempat pesan masuk diurai. Dua topik:
//   command : {"v":1,"status":"WATCH","confidence":0.71,...}
//             {"v":1,"cmd":"ACK"} / {"v":1,"cmd":"RESTART"}
//   service : Last Will perangkat atau dashboard ({"src":"dashboard",...})
static void on_message(char *topic, uint8_t *payload, unsigned int length) {
  static char buffer[768];
  unsigned int n = length < (sizeof(buffer) - 1) ? length : (sizeof(buffer) - 1);
  memcpy(buffer, payload, n);
  buffer[n] = '\0';

  DynamicJsonDocument doc(768);
  if (deserializeJson(doc, buffer, n) != DeserializationError::Ok) {
    return;
  }

  const bool is_service = (topic != nullptr) && (strcmp(topic, TOPIC_SERVICE) == 0);
  if (is_service) {
    const char *src = doc["src"] | "device";
    const char *status = doc["status"] | "";
    const char *device = doc["device"] | "";
    // Abaikan Last Will milik perangkat ini sendiri.
    if (strcmp(device, DEVICE_ID) == 0) return;
    bool online = !(strcmp(src, "dashboard") == 0 &&
                    strcmp(status, "NO_DATA") == 0);
    if (s_on_service != nullptr) s_on_service(src, online);
    return;
  }

  if (doc.containsKey("status")) {
    const char *status = doc["status"] | "NO_DATA";
    float confidence = doc["confidence"] | 0.0f;
    if (s_on_status != nullptr) s_on_status(status, confidence);
    return;
  }

  if (doc.containsKey("cmd")) {
    const char *cmd = doc["cmd"] | "";
    if (s_on_cmd != nullptr) s_on_cmd(cmd);
  }
}

static bool mqtt_connect() {
  static char will[160];
  snprintf(will, sizeof(will),
           "{\"v\":%d,\"status\":\"NO_DATA\",\"reason\":\"lwt\",\"device\":\"%s\"}",
           SCHEMA_VERSION, DEVICE_ID);

  if (!s_mqtt.connect(DEVICE_ID, TOPIC_SERVICE, 0, false, will)) {
    return false;
  }

  // Status keputusan (QoS 1) + perintah manual (ACK/RESTART) di satu topik.
  // Topik `ack` sudah dihapus sesuai feedback.
  s_mqtt.subscribe(TOPIC_COMMAND, 1);
  // Service: Last Will perangkat/dashboard.
  s_mqtt.subscribe(TOPIC_SERVICE, 0);
  return true;
}

void net_begin(StatusCallback on_status, CommandCallback on_cmd,
               ServiceCallback on_service) {
  s_on_status = on_status;
  s_on_cmd = on_cmd;
  s_on_service = on_service;

  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.persistent(false);

  s_mqtt.setServer(SP_MQTT_HOST, SP_MQTT_PORT);
  s_mqtt.setCallback(on_message);
  s_mqtt.setBufferSize(1024);
  s_mqtt.setKeepAlive(15);

  s_retry_at = 0;
}

void net_loop() {
  uint32_t now = millis();

  if (WiFi.status() != WL_CONNECTED) {
    if (!s_wifi_started || (int32_t)(now - s_retry_at) >= 0) {
      s_retry_at = now + NET_RETRY_MS;
      s_wifi_started = true;
      WiFi.begin(WIFI_SSID, WIFI_PASS);
    }
    return;
  }

  if (!s_ntp_started) {
    configTime(0, 0, NTP_SERVER_1, NTP_SERVER_2);
    s_ntp_started = true;
  }

  if (!s_mqtt.connected()) {
    if ((int32_t)(now - s_retry_at) >= 0) {
      s_retry_at = now + NET_RETRY_MS;
      mqtt_connect();
    }
    return;
  }

  s_mqtt.loop();
}

bool net_connected() { return WiFi.status() == WL_CONNECTED && s_mqtt.connected(); }

bool net_publish_telemetry(const char *json) {
  if (json == nullptr || !s_mqtt.connected()) return false;
  return s_mqtt.publish(TOPIC_TELEMETRY, json, false);
}

int net_rssi() {
  if (WiFi.status() != WL_CONNECTED) return 0;
  return WiFi.RSSI();
}

bool net_time_synced() {
  return time(nullptr) > 1700000000;  // setelah Nov 2023
}
