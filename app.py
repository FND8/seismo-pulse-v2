"""SeismoPulse - dashboard + inference (Streamlit, satu proses).

Menyatukan service inference (FR-5) dan dashboard (FR-6/FR-7/FR-8).
Dibaca dari environment:
    SP_BROKER, SP_PORT, SP_MODEL, SP_ALLOW_STUB, SP_GEMINI_MODEL,
    SP_ALLOW_KEY_INPUT
"""

import csv
import glob
import json
import os
import threading
import time
from collections import deque

import pandas as pd
import paho.mqtt.client as mqtt
import plotly.graph_objects as go
import streamlit as st

import llm_client
import llm_context
import schema

# --------------------------------------------------------------- LLM penjelasan (Gemini)
try:
    from google import genai
    from google.genai import types as genai_types
    _GENAI_AVAILABLE = True
except Exception:  # paket belum terpasang -> fallback teks statis
    genai = None
    genai_types = None
    _GENAI_AVAILABLE = False

GEMINI_MODEL = os.environ.get("SP_GEMINI_MODEL", "gemini-3.5-flash-lite")
GEMINI_TIMEOUT_DETIK = int(os.environ.get("SP_GEMINI_TIMEOUT", "12"))
GEMINI_CACHE_TTL_DETIK = int(os.environ.get("SP_GEMINI_CACHE_TTL", "300"))


def _gemini_api_key():
    """Ambil API key Gemini: st.secrets dulu (produksi), lalu input sidebar (dev)."""
    try:
        kunci = st.secrets.get("GEMINI_API_KEY")
        if kunci:
            return str(kunci)
    except Exception:
        pass
    return st.session_state.get("gemini_api_key_input", "")


def _allow_key_input():
    """Input API key di sidebar hanya untuk development.

    Saat demo/perekaman video, jalankan dengan SP_ALLOW_KEY_INPUT=0 dan isi
    key lewat .streamlit/secrets.toml supaya kolom key tidak tampil di layar.
    """
    return os.environ.get("SP_ALLOW_KEY_INPUT", "0") == "1"


def _konteks_llm(last, rows, model_version):
    """Susun konteks data dashboard untuk prompt LLM (hanya baca data).

    Nilai dibulatkan/diringkas agar cache tidak invalidasi setiap 2 detik.
    Tidak ada pengiriman perintah ke ESP32/motor/buzzer/restart di sini.
    """
    latest = rows[-1] if rows else None
    if latest is None:
        return None

    akhir = rows[-10:]
    hitung = {}
    for r in akhir:
        hitung[r.get("status", "-")] = hitung.get(r.get("status", "-"), 0) + 1
    riwayat = "; ".join("%s=%d" % (s, n) for s, n in sorted(hitung.items())) or "-"

    ts = str(last.get("ts", "-"))
    ts = ts[:16] if len(ts) > 16 else ts  # hingga presisi menit (stabilkan cache)

    rms = [latest.get("rms_x"), latest.get("rms_y"), latest.get("rms_z")]
    kurt = [latest.get("kurt_x"), latest.get("kurt_y"), latest.get("kurt_z")]
    crest = [latest.get("crest_x"), latest.get("crest_y"), latest.get("crest_z")]
    rms_values = [float(v) for v in rms if v is not None]
    kurt_values = [float(v) for v in kurt if v is not None]
    crest_values = [float(v) for v in crest if v is not None]

    return {
        "status": last.get("status", "-"),
        "confidence": round(float(last.get("confidence", 0.0)) * 100.0, 1),
        "proba": {
            k: round(float(v), 2) for k, v in (last.get("proba") or {}).items()
        },
        "rms_x": None if latest.get("rms_x") is None else round(float(latest["rms_x"]), 3),
        "rms_y": None if latest.get("rms_y") is None else round(float(latest["rms_y"]), 3),
        "rms_z": None if latest.get("rms_z") is None else round(float(latest["rms_z"]), 3),
        "rms_max": round(max(rms_values), 3) if rms_values else None,
        "kurt_max": round(max(kurt_values), 2) if kurt_values else None,
        "crest_max": round(max(crest_values), 2) if crest_values else None,
        "temp": None if latest.get("temp") is None else round(float(latest["temp"]), 1),
        "hum": None if latest.get("hum") is None else round(float(latest["hum"]), 1),
        "locked": bool(last.get("locked", last.get("status") == "MAINTENANCE")),
        "mode": last.get("mode", "-"),
        "ts": ts,
        "model_version": model_version,
        "riwayat": riwayat,
        "n_history": len(akhir),
    }


def _buat_prompt(ctx):
    p = ctx["proba"]
    return (
        "Anda adalah asisten pemantau mesin industri SeismoPulse. "
        "Jelaskan hasil prediksi saat ini kepada pengguna dalam bahasa Indonesia "
        "yang mudah dimengerti (hindari istilah terlalu teknis).\n\n"
        "Data terkini:\n"
        "- Status: {status}\n"
        "- Keyakinan model: {confidence}%\n"
        "- Probabilitas: HEALTHY {ph}%, WATCH {pw}%, MAINTENANCE {pm}%\n"
        "- Getaran RMS X/Y/Z: {rms_x} / {rms_y} / {rms_z} g (maks {rms_max} g)\n"
        "- Kurtosis maksimum: {kurt_max}\n"
        "- Crest factor maksimum: {crest_max}\n"
        "- Suhu: {temp}°C, kelembapan: {hum}%\n"
        "- Motor terkunci: {locked} (mode {mode})\n"
        "- Waktu prediksi: {ts}\n"
        "- Model: {model_version}\n"
        "- Ringkasan {n_history} data terakhir: {riwayat}\n\n"
        "Tugas:\n"
        "1. Jelaskan secara sederhana apa artinya status dan keyakinan ini.\n"
        "2. Sebutkan apakah mesin sehat, waspada, atau perlu perawatan, serta mengapa.\n"
        "3. Berikan satu rekomendasi sederhana (saran, bukan keputusan paksa).\n"
        "4. Jika data belum cukup atau belum ada, sampaikan itu dengan jujur.\n\n"
        "PENTING: Jawab HANYA berdasarkan data di atas. JANGAN mengirim perintah ke "
        "ESP32, motor, buzzer, atau meminta restart perangkat. Anda hanya penjelas, "
        "bukan pengambil keputusan.\n\n"
        "Tulis dalam bahasa Indonesia, singkat, mudah dimengerti, gunakan daftar poin."
    ).format(
        status=ctx["status"],
        confidence=ctx["confidence"],
        ph=round(p.get("HEALTHY", 0.0) * 100, 1),
        pw=round(p.get("WATCH", 0.0) * 100, 1),
        pm=round(p.get("MAINTENANCE", 0.0) * 100, 1),
        rms_x=ctx["rms_x"],
        rms_y=ctx["rms_y"],
        rms_z=ctx["rms_z"],
        rms_max=ctx["rms_max"],
        kurt_max=ctx["kurt_max"],
        crest_max=ctx["crest_max"],
        temp=ctx["temp"],
        hum=ctx["hum"],
        locked="ya" if ctx["locked"] else "tidak",
        mode=ctx["mode"],
        ts=ctx["ts"],
        model_version=ctx["model_version"],
        n_history=ctx["n_history"],
        riwayat=ctx["riwayat"],
    )


@st.cache_data(show_spinner=False, ttl=GEMINI_CACHE_TTL_DETIK)
def generate_explanation(ctx_json):
    """Buat penjelasan bahasa Indonesia melalui Gemini API (hanya baca data).

    Tidak ada pengiriman perintah ke ESP32/motor/buzzer/restart di sini.
    Kembalikan None jika LLM tidak tersedia/gagal (panggil gunakan fallback statis).
    """
    if not _GENAI_AVAILABLE:
        return None
    api_key = _gemini_api_key()
    if not api_key:
        return None
    try:
        ctx = json.loads(ctx_json)
    except Exception:
        return None
    try:
        client = genai.Client(
            api_key=api_key,
            http_options=genai_types.HttpOptions(
                timeout=GEMINI_TIMEOUT_DETIK * 1000
            ),
        )
        prompt = _buat_prompt(ctx)
        respons = client.models.generate_content(
            model=GEMINI_MODEL,
            contents=prompt,
        )
        teks = getattr(respons, "text", None) or ""
        if not teks.strip():
            return None
        return teks.strip()
    except Exception:
        return None


BROKER = os.environ.get("SP_BROKER", "broker.hivemq.com")
PORT = int(os.environ.get("SP_PORT", "1883"))
MODEL_PATH = os.environ.get("SP_MODEL", "ml/model.joblib")
ALLOW_STUB = os.environ.get("SP_ALLOW_STUB", "1") == "1"
SIM_MODE = False
LOG_DIR = "logs"
FEEDBACK_LOG = os.path.join(LOG_DIR, "feedback.csv")
SIM_LOG = os.path.join(LOG_DIR, "simulasi.csv")
LLM_CHAT_LOG = os.path.join(LOG_DIR, "llm_chat.csv")
KNOWLEDGE_PATH = "llm_knowledge.json"
COLLECT_DIR = "data"

COLOR = {
    "HEALTHY": "#16803c",
    "WATCH": "#f0a500",
    "MAINTENANCE": "#d92d20",
    "NO_DATA": "#6b7280",
    "WAITING": "#6b7280",
    "COLLECT": "#5267ff",
}

st.set_page_config(page_title="SeismoPulse", layout="wide", initial_sidebar_state="expanded")
st.markdown(
    "<style>section[data-testid='stSidebar'] { width: 360px !important; }</style>",
    unsafe_allow_html=True,
)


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


@st.cache_resource(show_spinner=False)
def get_feed():
    return Feed(get_artifact())


# --------------------------------------------------------------- UI
artifact = get_artifact()
feed = get_feed()
is_stub = schema.is_stub(artifact)
artifact_error = st.session_state.get("_artifact_error")
show_status = not (is_stub and not ALLOW_STUB) and not artifact_error

if artifact_error:
    st.error(
        "MODEL TIDAK COCOK DENGAN KONTRAK 12 FITUR. %s. "
        "Status/confidence disembunyikan sampai model diperbaiki." % artifact_error
    )
elif is_stub and not ALLOW_STUB:
    st.error(
        "MODEL BELUM TERSEDIA. Dashboard hanya menampilkan data sensor; "
        "status dan confidence disembunyikan. Jalankan training (Blok C) lalu muat ulang."
    )
elif is_stub:
    st.warning(
        "MODEL STUB (STUB-0.0). Status dan confidence TIDAK bermakna - "
        "ini aturan sederhana, bukan model hasil training."
    )

st.title("SeismoPulse - Deteksi Dini Kerusakan Mesin")
st.caption(
    "broker {}:{} | model {} | data {} | {} fitur".format(
        BROKER,
        PORT,
        artifact.get("model_version"),
        artifact.get("data_source"),
        len(schema.FEATURES),
    )
)

def live_panel():
    sim_mode = bool(st.session_state.get("sim_mode", SIM_MODE))
    collect_until = st.session_state.get("_collect_until")
    if collect_until is not None and time.time() >= float(collect_until):
        st.session_state["collect_mode"] = False
        st.session_state["_collect_until"] = None
        feed.set_collection(
            False,
            st.session_state.get("collect_label"),
            st.session_state.get("collect_session_id"),
        )
        written = max(0, len(feed.rows) - int(st.session_state.get("_collect_start_rows", 0)))
        st.session_state["_collect_last_msg"] = "Sesi 60 detik selesai (%d baris tertulis)." % written
    collection_mode = bool(st.session_state.get("collect_mode"))
    if (
        sim_mode
        and not collection_mode
        and (time.time() - feed.last_mqtt_ts) > 5.0
        and (time.time() - feed._last_sim) >= 2.0
    ):
        feed._last_sim = time.time()
        feed.inject_synthetic()

    with feed.lock:
        last = dict(feed.last)
        rows = list(feed.rows)
        counts = dict(feed.counts)
        mqtt_state = feed.mqtt_state

    latest = rows[-1] if rows else None

    columns = st.columns([2, 1, 1, 1, 1])
    if collection_mode:
        columns[0].metric("Status", "KOLEKSI")
        columns[1].metric("Confidence", "-")
    elif show_status:
        status_val = str(last["status"])
        status_colors = {
            "MAINTENANCE": "#ef4444",
            "WATCH": "#eab308",
            "HEALTHY": "#22c55e",
            "SAFE": "#22c55e",
        }
        color = status_colors.get(status_val.upper(), "inherit")
        with columns[0]:
            st.markdown(
                "<div style='font-size:0.875rem;opacity:0.75;margin-bottom:0.25rem;'>Status</div>"
                "<div style='font-size:2.25rem;font-weight:600;line-height:1.2;color:%s;'>%s</div>"
                % (color, status_val),
                unsafe_allow_html=True,
            )
        columns[1].metric("Confidence", "%.1f%%" % (last["confidence"] * 100.0))
    else:
        columns[0].metric("Status", "NO MODEL")
        columns[1].metric("Confidence", "-")
    columns[2].metric(
        "RMS X", "-" if latest is None or latest.get("rms_x") is None
        else "%.3f g" % float(latest["rms_x"])
    )
    columns[3].metric(
        "Suhu", "-" if latest is None or latest.get("temp") is None
        else "%.1f C" % float(latest["temp"])
    )
    columns[4].metric(
        "Latensi", "-" if latest is None else "%.0f ms" % latest["latency_ms"]
    )

    if collection_mode:
        st.info(
            "Mode koleksi aktif - label %s. Tidak ada command ke ESP32 dan tidak ada "
            "prediksi. Baris ditulis ke data/koleksi_YYYYMMDD.csv."
            % st.session_state.get("collect_label", "HEALTHY")
        )
    elif sim_mode:
        st.caption("Mode simulasi aktif - data diputar ulang dari CSV koleksi, bukan MQTT.")
        if feed._replay_frame() is None:
            st.info("Belum ada data/koleksi_*.csv untuk diputar ulang.")

    if not rows:
        st.info("Belum ada data. Jalankan sesi koleksi, replay, atau aktifkan Mode simulasi.")
        return

    frame = pd.DataFrame(rows)
    has_prediction = (
        show_status
        and "p_healthy" in frame.columns
        and bool((frame["status"] != "COLLECT").any())
    )

    ack_active = (last.get("status") == "MAINTENANCE") and not (collection_mode or sim_mode)
    if ack_active:
        st.markdown(
            '<span id="restart-yellow-style"></span>'
            "<style>"
            "div:has(#restart-yellow-style) + div[data-testid='stHorizontalBlock'] > div:nth-child(2) button {"
            "background-color: #f59e0b !important;"
            "color: #111827 !important;"
            "border-color: #d97706 !important;"
            "}"
            "div:has(#restart-yellow-style) + div[data-testid='stHorizontalBlock'] > div:nth-child(2) button:hover {"
            "background-color: #d97706 !important;"
            "}"
            "</style>",
            unsafe_allow_html=True,
        )
    button_ack, button_restart = st.columns(2)
    with button_ack:
        if st.button(
            "ACK - bisukan buzzer",
            type="primary" if ack_active else "secondary",
            use_container_width=True,
            disabled=not ack_active,
        ):
            st.toast("ACK terkirim" if feed.send("ACK") else "Gagal: MQTT tidak terhubung")
    with button_restart:
        if st.button(
            "Restart motor",
            use_container_width=True,
            disabled=collection_mode or sim_mode,
        ):
            st.toast(
                "RESTART terkirim" if feed.send("RESTART")
                else "Gagal: MQTT tidak terhubung"
            )

    window_options = {"30 titik": 30, "60 titik": 60, "120 titik": 120, "Semua": None}
    selected_window = st.segmented_control(
        "Rentang tampilan grafik",
        options=list(window_options.keys()),
        default="60 titik",
        key="chart_window",
    )
    window_size = window_options.get(selected_window or "60 titik")
    chart_frame = frame.tail(window_size) if window_size else frame

    left, right = st.columns(2)
    with left:
        figure = go.Figure()
        axis_color = {"rms_x": "#5267ff", "rms_y": "#16a34a", "rms_z": "#f97316"}
        for axis in ("rms_x", "rms_y", "rms_z"):
            if axis not in chart_frame.columns:
                continue
            figure.add_trace(
                go.Scatter(
                    x=chart_frame["ts"],
                    y=chart_frame[axis],
                    mode="lines",
                    name=axis,
                    line=dict(color=axis_color[axis], width=2),
                )
            )
        if "rms_x" in chart_frame.columns:
            status_colors = chart_frame["status"].map(COLOR).fillna("#6b7280")
            figure.add_trace(
                go.Scatter(
                    x=chart_frame["ts"],
                    y=chart_frame["rms_x"],
                    mode="markers",
                    name="status",
                    marker=dict(color=status_colors, size=7, line=dict(width=0)),
                    hovertext=chart_frame["status"],
                    hoverinfo="text+y",
                )
            )
        figure.update_layout(
            title="Getaran RMS per sumbu (g)",
            height=320,
            margin=dict(t=40, b=10),
            template="plotly_white",
        )
        st.plotly_chart(figure, use_container_width=True)

    with right:
        figure2 = go.Figure()
        if has_prediction:
            for name, color in (
                ("p_healthy", COLOR["HEALTHY"]),
                ("p_watch", COLOR["WATCH"]),
                ("p_maint", COLOR["MAINTENANCE"]),
            ):
                figure2.add_trace(
                    go.Scatter(
                        x=chart_frame["ts"],
                        y=chart_frame[name],
                        mode="lines",
                        name=name,
                        line=dict(color=color, width=2),
                    )
                )
            figure2.update_layout(
                title="Probabilitas per kelas",
                height=320,
                yaxis_range=[0, 1],
                margin=dict(t=40, b=10),
                template="plotly_white",
            )
        else:
            for name, color in (("temp", "#d97706"), ("hum", "#0284c7")):
                if name in chart_frame.columns:
                    figure2.add_trace(
                        go.Scatter(
                            x=chart_frame["ts"],
                            y=chart_frame[name],
                            mode="lines",
                            name=name,
                            line=dict(color=color, width=2),
                        )
                    )
            figure2.update_layout(
                title="Suhu (°C) dan kelembapan (%)",
                height=320,
                margin=dict(t=40, b=10),
                template="plotly_white",
            )
        st.plotly_chart(figure2, use_container_width=True)

    hdr_left, hdr_right = st.columns([3, 1], vertical_alignment="center")
    with hdr_left:
        st.subheader("Prediksi terakhir" if has_prediction else "Data sensor terakhir")
    with hdr_right:
        st.download_button(
            "Unduh log sesi (CSV)",
            frame.to_csv(index=False).encode("utf-8"),
            file_name="seismopulse_session.csv",
            mime="text/csv",
            use_container_width=True,
        )
    if has_prediction:
        columns_table = (
            ["ts", "status", "confidence", "p_healthy", "p_watch", "p_maint"]
            + list(schema.FEATURES)
            + ["temp", "hum"]
        )
    else:
        columns_table = (
            ["ts", "session_id", "pwm"]
            + list(schema.FEATURES)
            + ["temp", "hum"]
        )
        if "label" in frame.columns:
            columns_table.append("label")
    columns_table = [name for name in columns_table if name in frame.columns]
    st.dataframe(
        frame.tail(10)[columns_table].iloc[::-1],
        use_container_width=True,
        hide_index=True,
        column_config={"status": st.column_config.TextColumn("status", width="medium")},
    )

    st.caption(
        "{} pesan | {} ditolak | {} alert | {} koleksi | MQTT {} | sumber {} ".format(
            counts["msgs"],
            counts["bad"],
            counts["alerts"],
            counts["collected"],
            mqtt_state,
            last["src"],
        )
    )


if hasattr(st, "fragment"):

    @st.fragment(run_every=1.0)
    def _live_fragment():
        live_panel()

    _live_fragment()
else:
    live_panel()
    if st.button("Muat ulang"):
        st.rerun()


# --------------------------------------------------------------- Asisten Analisis (AI)
def _gemini_model():
    try:
        m = st.secrets.get("GEMINI_MODEL")
        if m and str(m).strip():
            return str(m).strip()
    except Exception:
        pass
    return GEMINI_MODEL


@st.cache_resource(show_spinner=False)
def _get_llm_client(api_key):
    return llm_client.create_client(api_key)


@st.cache_data(show_spinner=False)
def _load_knowledge(path=KNOWLEDGE_PATH):
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except Exception:
        return None


def _append_chat_log(pertanyaan, jawaban, model_name, status, panjang_konteks, latensi_ms, berhasil):
    fields = [
        "waktu", "pertanyaan", "jawaban", "model",
        "status", "panjang_konteks", "latensi_ms", "berhasil",
    ]
    row = {
        "waktu": time.strftime("%Y-%m-%d %H:%M:%S"),
        "pertanyaan": pertanyaan,
        "jawaban": jawaban,
        "model": model_name,
        "status": status,
        "panjang_konteks": panjang_konteks,
        "latensi_ms": latensi_ms,
        "berhasil": bool(berhasil),
    }
    feed._write_csv(LLM_CHAT_LOG, row, fields)


def _render_ai_assistant():
    hdr_left, hdr_right = st.columns([3, 1.4])
    with hdr_left:
        st.subheader("Asisten Analisis (AI)")
    with hdr_right:
        if st.button("Hapus percakapan", key="ai_clear_chat", type="primary", use_container_width=True):
            st.session_state["chat"] = []
            st.rerun()
    st.caption(
        "Jawaban dibuat oleh LLM dari data dashboard. LLM tidak dapat "
        "mengendalikan motor, buzzer, atau perangkat."
    )

    knowledge = _load_knowledge(KNOWLEDGE_PATH)
    if knowledge is None:
        st.caption("Info: `llm_knowledge.json` belum tersedia; perbandingan baseline normal dinonaktifkan.")

    api_key = _gemini_api_key()
    if not api_key or not _GENAI_AVAILABLE:
        st.info("API key Gemini belum tersedia di .streamlit/secrets.toml (atau SDK belum siap). Chatbot dinonaktifkan.")
        return

    if "chat" not in st.session_state:
        st.session_state["chat"] = []
    if "_chat_count" not in st.session_state:
        st.session_state["_chat_count"] = 0
    if "_last_chat_ts" not in st.session_state:
        st.session_state["_last_chat_ts"] = 0.0

    for msg in st.session_state["chat"]:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

    contoh_pertanyaan = [
        "Sejak kapan getaran mulai naik, dan sumbu mana yang paling berubah?",
        "Bandingkan kondisi sekarang dengan kondisi normal.",
        "Kenapa model memilih status ini, dan seberapa yakin?",
        "Apa yang sebaiknya saya periksa sekarang?",
    ]

    picked = None
    for idx, q in enumerate(contoh_pertanyaan):
        if st.button(q, key="ai_q_%d" % idx, use_container_width=True):
            picked = q

    spinner_slot = st.empty()
    typed = st.chat_input("Tanyakan kondisi mesin...")
    prompt_text = typed or picked

    if prompt_text:
        now_ts = time.time()
        if st.session_state["_chat_count"] >= 30:
            st.warning("Batas 30 pertanyaan per sesi tercapai.")
            return
        if (now_ts - st.session_state["_last_chat_ts"]) < 3.0:
            st.warning("Tunggu minimal 3 detik sebelum mengirim pertanyaan berikutnya.")
            return

        with feed.lock:
            rows_snap = list(feed.rows)
            events_snap = list(feed.events)
            last_status = str(feed.last.get("status", "-"))

        ctx_dict = llm_context.build_context(
            rows_snap, events_snap, knowledge, artifact, now=now_ts
        )
        ctx_json = json.dumps(ctx_dict, ensure_ascii=False)
        model_name = _gemini_model()
        client = _get_llm_client(api_key)

        with spinner_slot, st.spinner("Menganalisis data..."):
            ok, answer, latency_ms = llm_client.ask_gemini(
                client, model_name, ctx_json, st.session_state["chat"], prompt_text
            )

        st.session_state["chat"].append({"role": "user", "content": prompt_text})
        st.session_state["chat"].append({"role": "assistant", "content": answer})
        st.session_state["_chat_count"] += 1
        st.session_state["_last_chat_ts"] = time.time()

        _append_chat_log(
            prompt_text, answer, model_name, last_status, len(ctx_json), latency_ms, ok
        )
        st.rerun()


with st.sidebar:
    with st.expander(
        "Pengaturan & Koleksi Data",
        expanded=bool(st.session_state.get("collect_mode")),
    ):
        st.toggle(
            "Mode simulasi (FR-6)",
            value=SIM_MODE,
            key="sim_mode",
            help="Suntikkan data sintetis jika tidak ada telemetry MQTT selama > 5 detik.",
        )
        st.toggle(
            "Mode koleksi",
            key="collect_mode",
            help="Tulis telemetry ke data/koleksi_YYYYMMDD.csv. Tidak ada command dan tidak ada prediksi.",
        )
        col_label, col_sid = st.columns(2)
        with col_label:
            st.selectbox(
                "Label",
                options=list(schema.CLASSES),
                key="collect_label",
                disabled=not bool(st.session_state.get("collect_mode")),
            )
        with col_sid:
            st.text_input(
                "session_id",
                value="H01",
                key="collect_session_id",
                help="Format: H01-H06, W01-W06, M01-M06",
            )
        if st.button("Mulai sesi 60 detik", key="start_collect_60s", use_container_width=True):
            st.session_state["collect_mode"] = True
            st.session_state["_collect_until"] = time.time() + 60.0
            st.session_state["_collect_start_rows"] = len(feed.rows)
            st.session_state["_collect_last_msg"] = None
            st.rerun()
        if st.session_state.get("_collect_last_msg"):
            st.success(st.session_state["_collect_last_msg"])
    feed.set_collection(
        st.session_state.get("collect_mode"),
        st.session_state.get("collect_label"),
        st.session_state.get("collect_session_id"),
    )
    _render_ai_assistant()
