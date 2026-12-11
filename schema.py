"""SeismoPulse v3 - kontrak pesan MQTT.

Satu sumber kebenaran untuk nama field, urutan fitur, topik, dan aturan status.
Diimpor oleh notebook dan oleh app.py (proses Streamlit terpisah), sehingga
keduanya tidak bisa "melenceng" tanpa ketahuan.
"""
import os

import numpy as np

SCHEMA_VERSION = 1

# Kontrak Stage 3: 12 fitur getaran, urutan ini juga yang dipakai model.
# rms/p2p/kurt/crest untuk tiap sumbu X, Y, Z.
FEATURES = [
    "rms_x", "p2p_x", "kurt_x", "crest_x",
    "rms_y", "p2p_y", "kurt_y", "crest_y",
    "rms_z", "p2p_z", "kurt_z", "crest_z",
]
CLASSES = ["HEALTHY", "WATCH", "MAINTENANCE"]
PWM_LEVELS = [200]

def _resolve_topic_prefix():
    prefix = os.environ.get("SP_TOPIC_PREFIX", "").strip().strip("/")
    if prefix:
        return prefix
    try:
        import streamlit as st
        val = st.secrets.get("MQTT_TOPIC_PREFIX", "")
        if val:
            return str(val).strip().strip("/")
    except Exception:
        pass
    return "sp-contoh-acak"


TOPIC_PREFIX = _resolve_topic_prefix()
TOPIC_TELEMETRY = f"{TOPIC_PREFIX}/telemetry"
TOPIC_COMMAND = f"{TOPIC_PREFIX}/command"
TOPIC_STATUS = f"{TOPIC_PREFIX}/status"
TOPIC_SERVICE = f"{TOPIC_PREFIX}/service"

VALID_STATUS = ("HEALTHY", "WATCH", "MAINTENANCE", "NO_DATA")
MANUAL_COMMANDS = ("ACK", "RESTART")

# Field non-fitur yang wajib ada di telemetry.
REQUIRED_META = ("timestamp", "session_id", "pwm")


class FeatureMismatchError(ValueError):
    """Artefak model tidak memakai daftar/urutan FEATURES yang sama."""


def validate_telemetry(payload):
    """Validasi pesan telemetry. Kembalikan (ok, pesan)."""
    if not isinstance(payload, dict):
        return False, "payload bukan objek JSON"
    if payload.get("v") != SCHEMA_VERSION:
        return False, "versi skema tidak cocok: %r" % (payload.get("v"),)

    missing = [key for key in REQUIRED_META if key not in payload]
    if missing:
        return False, "field hilang: %s" % ", ".join(missing)

    session = payload.get("session_id")
    if not isinstance(session, str) or not session.strip():
        return False, "session_id harus string tidak kosong"

    for key in ("timestamp", "pwm"):
        try:
            value = float(payload[key])
        except (TypeError, ValueError):
            return False, "field %s bukan angka" % key
        if not np.isfinite(value):
            return False, "field %s tidak finite" % key

    if not 0 <= float(payload["pwm"]) <= 255:
        return False, "pwm di luar rentang 0..255"

    for key in FEATURES:
        if key not in payload:
            return False, "field hilang: %s" % key
        try:
            value = float(payload[key])
        except (TypeError, ValueError):
            return False, "field %s bukan angka" % key
        if not np.isfinite(value):
            return False, "field %s tidak finite" % key

    # Suhu/kelembapan untuk dashboard. Boleh 0 bila DHT gagal, tetapi kalau
    # dikirim harus tetap berupa angka yang valid.
    for key in ("temp", "hum"):
        if key in payload and payload[key] is not None:
            try:
                value = float(payload[key])
            except (TypeError, ValueError):
                return False, "field %s bukan angka" % key
            if not np.isfinite(value):
                return False, "field %s tidak finite" % key
    return True, "ok"


def validate_command(payload):
    """Validasi pesan command dari service inference."""
    if not isinstance(payload, dict):
        return False, "payload bukan objek JSON"
    if payload.get("status") not in VALID_STATUS:
        return False, "status tidak dikenal: %r" % (payload.get("status"),)
    return True, "ok"


def validate_manual_command(payload):
    """Validasi perintah manual yang dikirim di topik command."""
    if not isinstance(payload, dict):
        return False, "payload bukan objek JSON"
    if payload.get("cmd") not in MANUAL_COMMANDS:
        return False, "cmd tidak dikenal: %r" % (payload.get("cmd"),)
    return True, "ok"


def feature_vector(payload):
    """Susun vektor fitur. Urutan WAJIB mengikuti FEATURES."""
    return np.array([[float(payload[name]) for name in FEATURES]], dtype=float)


def argmax_status(proba, classes=None):
    """Tentukan status dari probabilitas tertinggi (sama dengan evaluasi model).

    Urutan kelas TIDAK boleh diasumsikan. Kelas diambil dari model.classes_
    (atau artefak) supaya probabilitas tidak tertukar antar kelas.
    """
    names = [str(name) for name in (classes or CLASSES)]
    values = [float(proba.get(name, 0.0)) for name in names]
    if not values:
        return "NO_DATA", 0.0
    index = int(np.argmax(values))
    return names[index], values[index]


def status_from_proba(proba, thresholds=None):
    """Kompatibilitas nama lama. Sekarang memakai argmax, bukan ambang ordinal."""
    del thresholds  # argumen lama sengaja diabaikan
    return argmax_status(proba, CLASSES)[0]


class StubRuleBasedClassifier:
    """BUKAN model hasil belajar.

    Pengganti sementara supaya pipa inference -> command -> dashboard bisa
    diuji sebelum model William tersedia. Aturannya hanya memakai rata-rata RMS
    ketiga sumbu dan diberi label STUB di dashboard. Jangan dikutip sebagai
    kinerja model.
    """

    classes_ = np.array(CLASSES)

    # Prototipe RMS rata-rata per kelas (g). Hanya untuk demo pipa:
    # jarak ke prototipe -> skor -> softmax. BUKAN hasil training.
    PROTOTIPE = {"HEALTHY": 0.185, "WATCH": 0.250, "MAINTENANCE": 0.342}
    SKALA = 0.020

    @staticmethod
    def _softmax(scores):
        values = np.asarray(scores, dtype=float)
        values = values - np.max(values)
        exp = np.exp(values)
        return exp / exp.sum()

    def predict_proba(self, X):
        matrix = np.asarray(X, dtype=float)
        idx = [FEATURES.index(name) for name in ("rms_x", "rms_y", "rms_z")]
        rms_mean = matrix[:, idx].mean(axis=1)

        rows = []
        for value in rms_mean:
            scores = [
                -abs(value - self.PROTOTIPE[name]) / self.SKALA
                for name in self.classes_
            ]
            rows.append(self._softmax(scores))
        return np.vstack(rows)


def build_stub_artifact():
    return {
        "model": StubRuleBasedClassifier(),
        "feature_names": list(FEATURES),
        "classes": list(CLASSES),
        "model_version": "STUB-0.0",
        "trained_at": None,
        "metrics": {},
        "data_source": "STUB",
    }


def is_stub(artifact):
    return str(artifact.get("model_version", "")).upper().startswith("STUB")


def load_or_stub(path):
    """Muat artefak model; kalau tidak ada, kembalikan stub (tanpa menulis file)."""
    if os.path.exists(path):
        import joblib

        artifact = joblib.load(path)
        names = artifact.get("feature_names")
        if names is None:
            names = artifact.get("features")
        if names is not None and list(names) != list(FEATURES):
            raise FeatureMismatchError(
                "artefak memakai fitur %r, schema memakai %r"
                % (list(names), list(FEATURES))
            )
        if "data_source" not in artifact:
            artifact["data_source"] = "UNKNOWN"
        if "model_version" not in artifact:
            artifact["model_version"] = artifact.get("winner_model_name", "UNKNOWN")
        if "classes" not in artifact:
            model_obj = artifact.get("model")
            if model_obj is not None and hasattr(model_obj, "classes_"):
                artifact["classes"] = [str(c) for c in model_obj.classes_]
            else:
                artifact["classes"] = list(CLASSES)
        return artifact
    return build_stub_artifact()
