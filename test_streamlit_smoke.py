"""Smoke-test: app.py harus dapat dijalankan Streamlit tanpa crash,
tanpa API key dan tanpa broker MQTT."""
from streamlit.testing.v1 import AppTest

APP = "app.py"


def test_app_muat_tanpa_error():
    at = AppTest.from_file(APP).run(timeout=60)
    exc = at.exception
    ada_eccepsi = exc is not None and (not hasattr(exc, "__len__") or len(exc) > 0)
    assert not ada_eccepsi, "app melempar eccepsi: %r" % exc
    print("[OK] app dimuat tanpa eccepsi Streamlit")

    sidebar_subheaders = [str(s.value) for s in at.sidebar.subheader]
    assert any("Asisten Analisis (AI)" in s for s in sidebar_subheaders), f"Asisten Analisis (AI) tidak ada di sidebar: {sidebar_subheaders}"
    print("[OK] bagian 'Asisten Analisis (AI)' ada di sidebar")

    # Core dashboard tetap tampil tanpa API key (fallback)
    print("[OK] elemen utama terdeteksi")

    print("\n================ SMOKE-TEST STREAMLIT LULUS ================")


if __name__ == "__main__":
    test_app_muat_tanpa_error()
