"""SeismoPulse - MQTT feed, inferensi, koleksi data, dan replay simulasi."""

import csv
import glob
import json
import os
import threading
import time
from collections import deque

import pandas as pd
import paho.mqtt.client as mqtt
import streamlit as st

import schema

BROKER = os.environ.get("SP_BROKER", "broker.hivemq.com")
PORT = int(os.environ.get("SP_PORT", "1883"))
MODEL_PATH = os.environ.get("SP_MODEL", "ml/model.joblib")
ALLOW_STUB = os.environ.get("SP_ALLOW_STUB", "1") == "1"
SIM_MODE = False
LOG_DIR = "logs"
FEEDBACK_LOG = os.path.join(LOG_DIR, "feedback.csv")
SIM_LOG = os.path.join(LOG_DIR, "simulasi.csv")
COLLECT_DIR = "data"

# --------------------------------------------------------------- artefak
@st.cache_resource(show_spinner=False)
def _load_artifact(path, mtime):
    # mtime ikut jadi cache key: model hasil training baru otomatis dipakai
    return schema.load_or_stub(path)


def get_artifact():
    mtime = os.path.getmtime(MODEL_PATH) if os.path.exists(MODEL_PATH) else 0.0
    try:
        return _load_artifact(MODEL_PATH, mtime)
    except Exception as exc:
        st.session_state["_artifact_error"] = str(exc)
        return schema.build_stub_artifact()


# --------------------------------------------------------------- feed MQTT
class Feed:
    """Subscriber telemetry sekaligus service inference (FR-5)."""

    def __init__(self, artifact):
        self.artifact = artifact
        self.model = artifact["model"]
        self.model_classes = [
            str(name)
            for name in getattr(self.model, "classes_", artifact.get("classes") or schema.CLASSES)
        ]
        self.lock = threading.RLock()
        self.log_lock = threading.Lock()
        self.rows = deque(maxlen=600)
        self.events = deque(maxlen=60)
        self.counts = {"msgs": 0, "bad": 0, "alerts": 0, "collected": 0}
        self.last = {
            "status": "WAITING",
            "confidence": 0.0,
            "proba": {},
            "latency_ms": 0.0,
            "src": "-",
            "ts": "-",
            "locked": False,
            "mode": "-",
        }
        self.last_mqtt_ts = 0.0
        self.mqtt_state = "menyambung"
        self.client = None
        self.collection_mode = False
        self.collection_label = "HEALTHY"
        self._last_sim = 0.0
        self._sim_index = 0
        self._add_event("dashboard mulai")
        self._start()

    def _add_event(self, text):
        self.events.append({"ts": time.time(), "event": str(text)})

    # ---- MQTT lifecycle ----
    def _start(self):
        try:
            client = mqtt.Client(
                callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
                client_id="sp-dash-%d" % os.getpid(),
            )
            # Last Will: kalau proses ini mati, broker memberi tahu firmware
            client.will_set(
                schema.TOPIC_SERVICE,
                json.dumps(
                    {"v": schema.SCHEMA_VERSION, "status": "NO_DATA", "src": "dashboard"}
                ),
                qos=1,
            )
            client.on_connect = self._on_connect
            client.on_disconnect = self._on_disconnect
            client.on_message = self._on_message
            client.connect_async(BROKER, PORT, keepalive=30)
            client.loop_start()
            self.client = client
        except Exception as exc:
            self.mqtt_state = "gagal: %s" % exc

    def _on_connect(self, client, userdata, flags, reason_code, properties=None):
        if getattr(reason_code, "value", reason_code) == 0:
            self.mqtt_state = "terhubung"
            client.subscribe(schema.TOPIC_TELEMETRY, qos=1)
            client.subscribe(schema.TOPIC_SERVICE, qos=1)
        else:
            self.mqtt_state = "gagal rc=%s" % reason_code

    def _on_disconnect(self, client, userdata, flags, reason_code, properties=None):
        self.mqtt_state = "terputus"

    def _on_message(self, client, userdata, msg):
        try:
            payload = json.loads(msg.payload.decode("utf-8"))
        except Exception:
            with self.lock:
                self.counts["bad"] += 1
            return

        if msg.topic == schema.TOPIC_SERVICE:
            # Last Will perangkat (dashboard sendiri tidak perlu ditampilkan).
            if payload.get("status") == "NO_DATA" and payload.get("src") != "dashboard":
                with self.lock:
                    self.last["status"] = "NO_DATA"
                    self.last["src"] = "service"
                    self._add_event("NO_DATA dari perangkat")
                self.mqtt_state = "perangkat NO_DATA"
            return

        if msg.topic != schema.TOPIC_TELEMETRY:
            return

        self.last_mqtt_ts = time.time()
        self.process(payload, publish=True, source="mqtt")

    # ---- pipeline ----
    def set_collection(self, aktif, label, session_id=None):
        self.collection_mode = bool(aktif)
        self.collection_label = str(label or "HEALTHY").upper()
        self.collection_session_id = str(session_id).strip() if session_id else ""

    def process(self, payload, publish=True, source="mqtt"):
        received = time.time()
        ok, _reason = schema.validate_telemetry(payload)
        if not ok:
            with self.lock:
                self.counts["bad"] += 1
            return None

        if self.collection_mode:
            return self._process_collection(payload, source, received)

        vector = schema.feature_vector(payload)
        try:
            with self.lock:
                raw = self.model.predict_proba(
                    pd.DataFrame(vector, columns=schema.FEATURES)
                )[0]
        except Exception:
            with self.lock:
                self.counts["bad"] += 1
            return None

        proba = {
            name: float(value)
            for name, value in zip(self.model_classes, raw)
        }
        status, confidence = schema.argmax_status(proba, self.model_classes)

        device_ts = float(payload.get("timestamp", received) or received)
        latency_ms = 0.0
        if device_ts > 1_000_000_000.0:  # epoch, bukan uptime millis/1000
            latency_ms = max(0.0, (received - device_ts) * 1000.0)

        locked = bool(payload.get("locked", status == "MAINTENANCE"))
        mode = str(payload.get("mode", "-"))

        command = {
            "v": schema.SCHEMA_VERSION,
            "status": status,
            "confidence": round(confidence, 4),
            "proba": {key: round(value, 4) for key, value in proba.items()},
            "model_version": self.artifact.get("model_version", "?"),
            "data_source": self.artifact.get("data_source", "?"),
            "locked": locked,
            "mode": mode,
            "ts": round(received, 3),
        }

        if publish and self.client is not None:
            try:
                self.client.publish(schema.TOPIC_COMMAND, json.dumps(command), qos=1)
                self.client.publish(schema.TOPIC_STATUS, json.dumps(command), qos=0)
            except Exception:
                pass

        row = self._base_row(payload, received)
        row.update(
            {
                "status": status,
                "confidence": round(confidence, 4),
                "p_healthy": round(proba.get("HEALTHY", 0.0), 4),
                "p_watch": round(proba.get("WATCH", 0.0), 4),
                "p_maint": round(proba.get("MAINTENANCE", 0.0), 4),
                "latency_ms": round(latency_ms, 1),
                "model_version": command["model_version"],
                "data_source": command["data_source"],
                "source": source,
                "locked": locked,
                "mode": mode,
            }
        )

        with self.lock:
            prev_status = self.last.get("status")
            prev_locked = bool(self.last.get("locked"))
            self.counts["msgs"] += 1
            if status == "MAINTENANCE":
                self.counts["alerts"] += 1
            if prev_status != status and prev_status not in (None, "WAITING"):
                self._add_event("status berubah %s -> %s" % (prev_status, status))
            if locked and not prev_locked:
                self._add_event("motor terkunci (MAINTENANCE)")
            self.rows.append(row)
            self.last = {
                "status": status,
                "confidence": confidence,
                "proba": proba,
                "latency_ms": latency_ms,
                "src": source,
                "ts": row["ts"],
                "locked": locked,
                "mode": mode,
            }

        self._append_feedback(row)
        return command

    def _base_row(self, payload, received):
        row = {
            "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
            "received_at": round(received, 3),
            "timestamp": payload.get("timestamp"),
            "device_ts": payload.get("timestamp"),
            "session_id": getattr(self, "collection_session_id", "") or payload.get("session_id", ""),
            "pwm": payload.get("pwm", -1),
            "temp": payload.get("temp"),
            "hum": payload.get("hum"),
            "dht_ok": payload.get("dht_ok"),
            "samples": payload.get("samples"),
        }
        for name in schema.FEATURES:
            row[name] = payload.get(name)
        return row

    def _process_collection(self, payload, source, received):
        row = self._base_row(payload, received)
        row.update(
            {
                "status": "COLLECT",
                "confidence": 0.0,
                "p_healthy": 0.0,
                "p_watch": 0.0,
                "p_maint": 0.0,
                "latency_ms": 0.0,
                "model_version": "-",
                "data_source": "COLLECT",
                "source": source,
                "label": self.collection_label,
                "locked": bool(payload.get("locked", False)),
                "mode": str(payload.get("mode", "-")),
            }
        )
        self._append_collection(payload)
        with self.lock:
            self.counts["msgs"] += 1
            self.counts["collected"] += 1
            self.rows.append(row)
            self.last = {
                "status": "COLLECT",
                "confidence": 0.0,
                "proba": {},
                "latency_ms": 0.0,
                "src": source,
                "ts": row["ts"],
                "locked": row["locked"],
                "mode": row["mode"],
            }
        return None

    def _write_csv(self, path, row, fields, count_key=None):
        try:
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            with self.log_lock:
                if os.path.exists(path):
                    try:
                        with open(path, newline="", encoding="utf-8") as handle:
                            header = next(csv.reader(handle), [])
                    except Exception:
                        header = []
                    if header != list(fields):
                        backup = path + time.strftime(".bak-%Y%m%d-%H%M%S")
                        try:
                            os.replace(path, backup)
                        except Exception:
                            pass
                is_new = not os.path.exists(path)
                with open(path, "a", newline="", encoding="utf-8") as handle:
                    writer = csv.DictWriter(handle, fieldnames=list(fields))
                    if is_new:
                        writer.writeheader()
                    writer.writerow({key: row.get(key, "") for key in fields})
                    handle.flush()
            return True
        except Exception:
            return False

    def _append_collection(self, payload):
        fields = (
            ["timestamp", "received_at", "session_id", "pwm"]
            + list(schema.FEATURES)
            + ["temp", "hum", "label"]
        )
        row = {
            "timestamp": payload.get("timestamp"),
            "received_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "session_id": getattr(self, "collection_session_id", "") or payload.get("session_id", ""),
            "pwm": payload.get("pwm", -1),
            "temp": payload.get("temp"),
            "hum": payload.get("hum"),
            "label": self.collection_label,
        }
        for name in schema.FEATURES:
            row[name] = payload.get(name)
        path = os.path.join(
            COLLECT_DIR, "koleksi_%s.csv" % time.strftime("%Y%m%d")
        )
        self._write_csv(path, row, fields)

    def _append_feedback(self, row):
        """FR-8: prediksi vs label aktual. Simulasi ditulis terpisah."""
        fields = (
            [
                "ts", "received_at", "timestamp", "device_ts", "session_id", "pwm",
                "status", "confidence", "p_healthy", "p_watch", "p_maint",
            ]
            + list(schema.FEATURES)
            + [
                "temp", "hum", "latency_ms", "model_version", "data_source",
                "source", "locked", "mode",
            ]
        )
        path = SIM_LOG if row.get("source") == "simulasi" else FEEDBACK_LOG
        self._write_csv(path, row, fields)

    # ---- aksi manual ----
    def send(self, kind):
        if self.client is None:
            return False
        if kind not in schema.MANUAL_COMMANDS:
            return False
        try:
            self.client.publish(
                schema.TOPIC_COMMAND,
                json.dumps({"v": schema.SCHEMA_VERSION, "cmd": kind}),
                qos=1,
            )
            with self.lock:
                self._add_event("perintah %s dikirim" % kind)
            return True
        except Exception:
            return False

    def _replay_frame(self):
        files = sorted(glob.glob(os.path.join(COLLECT_DIR, "koleksi_*.csv")))
        if not files:
            return None
        try:
            frame = pd.read_csv(files[-1])
        except Exception:
            return None
        if frame.empty:
            return None
        missing = [name for name in schema.FEATURES if name not in frame.columns]
        if missing:
            return None
        return frame

    def inject_synthetic(self):
        """Mode simulasi FR-6: putar ulang CSV koleksi, tanpa MQTT/command."""
        frame = self._replay_frame()
        if frame is None:
            return None
        self._sim_index = (self._sim_index + 1) % len(frame)
        record = frame.iloc[self._sim_index]
        payload = {
            "v": schema.SCHEMA_VERSION,
            "session_id": str(record.get("session_id", "simulasi")),
            "timestamp": float(record.get("timestamp", time.time()) or time.time()),
            "pwm": int(float(record.get("pwm", 200) or 200)),
            "temp": float(record.get("temp", 0.0) or 0.0),
            "hum": float(record.get("hum", 0.0) or 0.0),
            "dht_ok": True,
            "samples": int(float(record.get("samples", 0) or 0)),
            "locked": False,
            "mode": "SIMULASI",
        }
        for name in schema.FEATURES:
            payload[name] = float(record.get(name, 0.0) or 0.0)
        return self.process(payload, publish=False, source="simulasi")
