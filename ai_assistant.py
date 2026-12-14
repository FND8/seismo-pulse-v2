"""SeismoPulse - Asisten Analisis AI (Gemini)."""

import csv
import json
import os
import time

import streamlit as st

import llm_client
import llm_context

LOG_DIR = "logs"
LLM_CHAT_LOG = os.path.join(LOG_DIR, "llm_chat.csv")
KNOWLEDGE_PATH = "llm_knowledge.json"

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


def _render_ai_assistant(feed, artifact):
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

    chat_container = st.container()
    with chat_container:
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

        with chat_container:
            with st.chat_message("user"):
                st.markdown(prompt_text)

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
        with chat_container:
            with st.chat_message("assistant"):
                st.markdown(answer)
        st.session_state["_chat_count"] += 1
        st.session_state["_last_chat_ts"] = time.time()

        _append_chat_log(
            prompt_text, answer, model_name, last_status, len(ctx_json), latency_ms, ok
        )


