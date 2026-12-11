"""Penyusun konteks JSON untuk Asisten Analisis SeismoPulse (tanpa Streamlit/MQTT)."""
from collections import Counter
import json
import time

import schema

MAX_CONTEXT_CHARS = 12000
TREND_FEATURES = (
    "rms_x", "rms_y", "rms_z",
    "kurt_x", "kurt_y", "kurt_z",
    "crest_x", "crest_y", "crest_z",
)
BATASAN_SISTEM = (
    "Model hanya berlaku pada PWM 200 dan hanya mengenali ketidakseimbangan bilah. "
    "Kerusakan lain (bearing, dudukan longgar) tidak dilatih."
)


def _row_time(row, default_now):
    for key in ("received_at", "timestamp"):
        val = row.get(key)
        if val is not None:
            try:
                f = float(val)
                if f > 1_000_000_000.0:
                    return f
            except (TypeError, ValueError):
                pass
    return default_now


def _format_rel_time(delta_sec):
    mins = int(round(max(0.0, delta_sec) / 60.0))
    if mins <= 0:
        return "baru saja"
    return "-%d menit" % mins


def _build_trend(history_rows, now):
    buckets = {}
    for row in history_rows:
        t = _row_time(row, now)
        delta = now - t
        if delta < 0 or delta > 900.0:
            continue
        minute_idx = int(delta // 60.0)
        buckets.setdefault(minute_idx, []).append(row)

    trend = []
    for minute_idx in sorted(buckets.keys(), reverse=True):
        items = buckets[minute_idx]
        statuses = [str(r.get("status", "-")) for r in items]
        top_status = Counter(statuses).most_common(1)[0][0]
        confs = [float(r.get("confidence", 0.0) or 0.0) for r in items]
        entry = {
            "menit_ke": -minute_idx,
            "jumlah_baris": len(items),
            "status_terbanyak": top_status,
            "rata_rata_confidence": round(sum(confs) / len(confs), 3),
        }
        for feat in TREND_FEATURES:
            vals = [float(r[feat]) for r in items if r.get(feat) is not None]
            if vals:
                entry[feat] = {
                    "mean": round(sum(vals) / len(vals), 4),
                    "max": round(max(vals), 4),
                }
        trend.append(entry)
    return trend


def build_context(history_rows, events=None, knowledge=None, model_info=None, now=None):
    """Susun konteks ringkas & aman untuk dikirim sebagai JSON ke Gemini."""
    if not history_rows:
        return {"data_tersedia": False}

    now_ts = float(now if now is not None else time.time())
    latest = history_rows[-1]
    latest_ts = _row_time(latest, now_ts)

    fitur_terakhir = {}
    for name in schema.FEATURES:
        val = latest.get(name)
        fitur_terakhir[name] = None if val is None else round(float(val), 4)

    sekarang = {
        "status": str(latest.get("status", "-")),
        "confidence": round(float(latest.get("confidence", 0.0) or 0.0), 3),
        "probabilitas": {
            "HEALTHY": round(float(latest.get("p_healthy", 0.0) or 0.0), 3),
            "WATCH": round(float(latest.get("p_watch", 0.0) or 0.0), 3),
            "MAINTENANCE": round(float(latest.get("p_maint", 0.0) or 0.0), 3),
        },
        "fitur": fitur_terakhir,
        "temp": None if latest.get("temp") is None else round(float(latest["temp"]), 1),
        "hum": None if latest.get("hum") is None else round(float(latest["hum"]), 1),
        "motor_terkunci": bool(latest.get("locked", latest.get("status") == "MAINTENANCE")),
        "umur_data_detik": round(max(0.0, now_ts - latest_ts), 1),
    }

    knowledge = knowledge if isinstance(knowledge, dict) else {}
    baseline = knowledge.get("baseline_healthy") or {}
    baseline_tersedia = bool(baseline)
    if baseline_tersedia:
        dibanding_normal = {}
        for name in schema.FEATURES:
            cur = latest.get(name)
            base_mean = (baseline.get(name) or {}).get("mean")
            if cur is not None and base_mean not in (None, 0):
                dibanding_normal[name] = round(float(cur) / float(base_mean), 2)
            else:
                dibanding_normal[name] = None
    else:
        dibanding_normal = None

    kejadian = []
    for ev in (events or [])[-30:]:
        ev_ts = float(ev.get("ts", now_ts))
        kejadian.append(
            {
                "waktu_relatif": _format_rel_time(now_ts - ev_ts),
                "kejadian": str(ev.get("event", "")),
            }
        )

    model_info = model_info if isinstance(model_info, dict) else {}
    feat_imp = knowledge.get("feature_importance") or {}
    top_5_imp = sorted(feat_imp.items(), key=lambda x: float(x[1]), reverse=True)[:5]
    model_block = {
        "nama": model_info.get("winner_model_name") or model_info.get("model_version", "-"),
        "versi": model_info.get("model_version", "-"),
        "tanggal_training": model_info.get("trained_at_utc") or model_info.get("trained_at"),
        "metrik_cv": model_info.get("winner_cv_metrics") or model_info.get("metrics") or {},
        "feature_importance_top5": [
            {"fitur": k, "skor": round(float(v), 4)} for k, v in top_5_imp
        ],
    }

    ctx = {
        "data_tersedia": True,
        "sekarang": sekarang,
        "tren_15_menit": _build_trend(history_rows, now_ts),
        "baseline_tersedia": baseline_tersedia,
        "dibanding_normal": dibanding_normal,
        "kejadian": kejadian,
        "model": model_block,
        "pengetahuan": {
            "arti_fitur": knowledge.get("arti_fitur", {}),
            "arti_kelas": knowledge.get("arti_kelas", {}),
        },
        "batasan_sistem": BATASAN_SISTEM,
    }

    while len(json.dumps(ctx, ensure_ascii=False)) > MAX_CONTEXT_CHARS and ctx["tren_15_menit"]:
        ctx["tren_15_menit"].pop(0)

    return ctx
