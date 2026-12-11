"""Unit test untuk llm_context.build_context."""
import json
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import llm_context
import schema


def _sample_row(ts, status="WATCH", rms=0.25):
    row = {
        "received_at": ts,
        "timestamp": ts,
        "session_id": "S01",
        "device": "sp-esp32-samsul",
        "status": status,
        "confidence": 0.91,
        "p_healthy": 0.05,
        "p_watch": 0.91,
        "p_maint": 0.04,
        "temp": 31.2,
        "hum": 60.5,
        "locked": status == "MAINTENANCE",
    }
    for name in schema.FEATURES:
        row[name] = rms
    return row


def test_data_kosong():
    ctx = llm_context.build_context([], [], None, None, now=1765363200.0)
    assert ctx == {"data_tersedia": False}


def test_baseline_tidak_ada():
    now = 1765363200.0
    ctx = llm_context.build_context([_sample_row(now - 2)], [], None, None, now=now)
    assert ctx["data_tersedia"] is True
    assert ctx["baseline_tersedia"] is False
    assert ctx["dibanding_normal"] is None


def test_pemangkasan_ukuran_maksimal():
    now = 1765363200.0
    rows = [_sample_row(now - i * 2) for i in range(450)]
    events = [{"ts": now - i * 10, "event": f"event ke-{i} " + ("x" * 200)} for i in range(30)]
    ctx = llm_context.build_context(rows, events, None, None, now=now)
    encoded = json.dumps(ctx, ensure_ascii=False)
    assert len(encoded) <= llm_context.MAX_CONTEXT_CHARS


def test_tidak_ada_field_terlarang():
    now = 1765363200.0
    ctx = llm_context.build_context([_sample_row(now - 2)], [], None, None, now=now)
    encoded = json.dumps(ctx, ensure_ascii=False).lower()
    for forbidden in ("session_id", "api_key", "broker", "sp-esp32-samsul"):
        assert forbidden not in encoded
