"""Stress-test integrasi LLM Gemini di app.py (tanpa perlu menjalankan Streamlit penuh).

Menguji:
  - fallback teks statis untuk semua status (HEALTHY / WATCH / MAINTENANCE / NO_DATA)
  - generate_explanation mengembalikan Tanpa API key & saat offline
  - konteks LLM stabil saat data kosong / riwayat besar (300 baris)
  - prompt hanya berisi data, tidak ada kata perintah ke ESP32/motor/buzzer/restart
  - cache clear tidak error
  - app dapat diimpor tanpa st.secrets / tanpa API key (dashboard inti tetap hidup)
"""
import json
import sys
import types

# --------------------------------------------------------------- stub streamlit
stub = types.ModuleType("streamlit")


class _Col:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def metric(self, *a, **k):
        pass


def _noop(*a, **k):
    return None


def _decorator(func=None, **k):
    def wrap(f):
        f.clear = lambda: None
        f.cache_info = lambda: None
        return f

    return wrap(func) if func else wrap


class _Session(dict):
    def get(self, k, d=None):
        return super().get(k, d)


class _Secrets(dict):
    def get(self, k, d=None):
        return super().get(k, d)


class _Sidebar:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def header(self, *a, **k):
        pass

    def toggle(self, *a, **k):
        return False

    def text_input(self, *a, **k):
        return None

    def write(self, *a, **k):
        pass

    def divider(self):
        pass

    def caption(self, *a, **k):
        pass


stub.set_page_config = _noop
stub.title = _noop
stub.caption = _noop
stub.error = _noop
stub.warning = _noop
stub.info = _noop
stub.success = _noop
stub.cache_data = _decorator
stub.cache_resource = _decorator
stub.fragment = _decorator
stub.session_state = _Session()
stub.secrets = _Secrets()
stub.sidebar = _Sidebar()
stub.header = _noop
stub.toggle = lambda *a, **k: False
stub.text_input = lambda *a, **k: None
stub.divider = _noop
stub.write = _noop
stub.metric = _noop
stub.subheader = _noop
stub.columns = lambda *a, **k: [_Col()] * (a[0] if a and isinstance(a[0], int) else (len(a[0]) if a else 0))
stub.button = lambda *a, **k: False
stub.selectbox = lambda *a, **k: (k.get("options") or (a[1] if len(a) > 1 else [None]))[0]
stub.download_button = lambda *a, **k: None
stub.dataframe = lambda *a, **k: None
stub.plotly_chart = lambda *a, **k: None
stub.markdown = lambda *a, **k: None
stub.expander = lambda *a, **k: _Sidebar()
stub.toast = lambda *a, **k: None

sys.modules["streamlit"] = stub

import app  # noqa: E402

# --------------------------------------------------------------- data uji
MODEL_VERSION = "STUB-0.0"

BASE_ROW = {
    "ts": "2026-12-10 09:00:00",
    "status": "HEALTHY",
    "confidence": 0.92,
    "proba": {"HEALTHY": 0.92, "WATCH": 0.05, "MAINTENANCE": 0.03},
    "rms_x": 0.181, "p2p_x": 0.702, "kurt_x": 2.51, "crest_x": 1.92,
    "rms_y": 0.174, "p2p_y": 0.680, "kurt_y": 2.47, "crest_y": 1.88,
    "rms_z": 0.190, "p2p_z": 0.735, "kurt_z": 2.60, "crest_z": 1.95,
    "temp": 29.5,
    "hum": 61.0,
    "locked": False,
    "mode": "RUNNING",
    "source": "mqtt",
}


def make_rows(status, n=10, conf=0.8):
    rows = []
    for i in range(n):
        r = dict(BASE_ROW)
        r["status"] = status
        r["confidence"] = conf
        r["ts"] = "2026-12-10 09:00:%02d" % i
        r["rms_x"] = 0.181 + i * 0.002
        rows.append(r)
    return rows


errors = []


def cek(nama, kondisi, keterangan=""):
    status = "OK " if kondisi else "GAGAL"
    print("[%s] %s %s" % (status, nama, keterangan))
    if not kondisi:
        errors.append(nama)


# 1. dashboard dapat diimpor tanpa secrets / API key
cek("impor app tanpa API key", True, "modul app dimuat")

# 2. generate_explanation tanpa kunci -> None (fallback)
ctx_json = json.dumps(BASE_ROW, ensure_ascii=False)
res = app.generate_explanation(json.dumps(app._konteks_llm(BASE_ROW, [BASE_ROW], MODEL_VERSION), ensure_ascii=False))
cek("generate_explanation tanpa kunci -> None", res is None, "hasil=%r" % res)
app.generate_explanation.clear()
cek("generate_explanation.clear() tidak error", True)

# 3. static fallback untuk semua status
for status in ["HEALTHY", "WATCH", "MAINTENANCE"]:
    ctx = app._konteks_llm(
        {"status": status, "confidence": 0.8, "proba": {"HEALTHY": 0.1, "WATCH": 0.1, "MAINTENANCE": 0.8}},
        make_rows(status, 5),
        MODEL_VERSION,
    )
    teks = app._penjelasan_statis(ctx)
    cek("fallback %s non-kosong" % status, bool(teks and len(teks) > 20), "len=%d" % len(teks))
    cek("fallback %s berbahasa Indonesia" % status, any(k in teks for k in ["Mesin", "model", "Saran"]), teks[:60])

# 4. konteks LLM: data kosong -> None
cek("konteks rows kosong -> None", app._konteks_llm(BASE_ROW, [], MODEL_VERSION) is None)

# 5. konteks LLM: riwayat besar (300 baris) tetap stabil & hanya ambil 10
banyak = make_rows("MAINTENANCE", 300, 0.9)
ctx = app._konteks_llm(BASE_ROW, banyak, MODEL_VERSION)
cek("konteks riwayat 300 -> n_history<=10", ctx["n_history"] <= 10, "n=%d" % ctx["n_history"])
cek("konteks riwayat 300 -> riwayat ada", bool(ctx["riwayat"]))

# 6. prompt secara tegas melarang pengiriman perintah ke hardware (baca saja)
ctx = app._konteks_llm(BASE_ROW, make_rows("MAINTENANCE"), MODEL_VERSION)
prompt = app._buat_prompt(ctx)
cek("prompt berisi larangan perintah hardware", "JANGAN mengirim perintah" in prompt and "ESP32" in prompt)
cek("prompt menyatakan AI bukan pengambil keputusan", "bukan pengambil keputusan" in prompt)
cek("prompt berbahasa Indonesia", any(k in prompt for k in ["Status", "Keyakinan", "Saran"]))

# 7. generate_explanation saat ada kunci tapi offline -> None (gagal jaringan ditangani)
import app as _app

_secrets_asli = _app.st.secrets
_app.st.secrets = _Secrets({"GEMINI_API_KEY": "kunci-palsu-tidak-valid"})
res_offline = app.generate_explanation(json.dumps(ctx, ensure_ascii=False))
cek("generate_explanation offline -> None (jaringan gagal ditangani)", res_offline is None, "hasil=%r" % res_offline)
_app.st.secrets = _secrets_asli

# 8. generate_explanation hanya baca data: tidak ada referensi feed.send / publish di fungsi
import inspect

src = inspect.getsource(app.generate_explanation)
cek("generate_explanation tidak memanggil feed.send", "feed.send" not in src)
cek("generate_explanation tidak publish MQTT", "publish" not in src and "TOPIC_COMMAND" not in src)

# 9. cache ttl/model konstanta ada
cek("konstanta GEMINI_TIMEOUT_DETIK > 0", app.GEMINI_TIMEOUT_DETIK > 0)
cek("konstanta GEMINI_CACHE_TTL_DETIK > 0", app.GEMINI_CACHE_TTL_DETIK > 0)

# --------------------------------------------------------------- ringkasan
print("\n================ RINGKASAN STRESS-TEST ================")
if errors:
    print("GAGAL (%d):" % len(errors))
    for e in errors:
        print(" -", e)
    sys.exit(1)
else:
    print("SEMUA PENGUJIAN LLLM STRESS-TEST LULUS")
