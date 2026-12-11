"""Klien Gemini SDK (google-genai) untuk Asisten Analisis SeismoPulse.

Modul ini tidak mengimpor paho-mqtt maupun Streamlit.
"""
import time

from google import genai
from google.genai import types

from llm_prompt import SYSTEM_PROMPT

DEFAULT_TIMEOUT_SEC = 20
UNAVAILABLE_MSG = "Asisten AI sedang tidak tersedia. Coba lagi sebentar."


def create_client(api_key, timeout_sec=DEFAULT_TIMEOUT_SEC):
    """Buat instance genai.Client dengan timeout default 20 detik."""
    if not api_key or not str(api_key).strip():
        return None
    return genai.Client(
        api_key=str(api_key).strip(),
        http_options=types.HttpOptions(timeout=int(timeout_sec) * 1000),
    )


def format_history(chat_history, max_turns=6):
    """Ringkas maksimal 6 giliran percakapan terakhir menjadi teks."""
    if not chat_history:
        return "(belum ada)"
    recent = chat_history[-(max_turns * 2):]
    lines = []
    for item in recent:
        role = "Operator" if item.get("role") == "user" else "Asisten"
        content = str(item.get("content", "")).strip()
        if content:
            lines.append("%s: %s" % (role, content))
    return "\n".join(lines) if lines else "(belum ada)"


def format_contents(context_json, chat_history, question):
    """Susun satu pesan user sesuai format kontrak."""
    return (
        "KONTEKS DATA (JSON):\n%s\n\nRIWAYAT:\n%s\n\nPERTANYAAN:\n%s"
        % (context_json, format_history(chat_history), str(question).strip())
    )


def ask_gemini(client, model_name, context_json, chat_history, question):
    """Panggil Gemini API dan kembalikan (berhasil, teks_jawaban, latensi_ms)."""
    t0 = time.time()
    if client is None or not model_name:
        return False, UNAVAILABLE_MSG, 0.0

    contents = format_contents(context_json, chat_history, question)
    try:
        resp = client.models.generate_content(
            model=str(model_name).strip(),
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                temperature=0.2,
                max_output_tokens=800,
            ),
        )
        text = (getattr(resp, "text", None) or "").strip()
        latency_ms = round((time.time() - t0) * 1000.0, 1)
        if not text:
            return False, UNAVAILABLE_MSG, latency_ms
        return True, text, latency_ms
    except Exception:
        latency_ms = round((time.time() - t0) * 1000.0, 1)
        return False, UNAVAILABLE_MSG, latency_ms
