#!/usr/bin/env python3
"""Uji firmware di host (tanpa ESP32).

1. Menyusun JSON telemetri dengan kode C++ asli (telemetry.cpp), lalu
   memvalidasinya memakai schema.py - kontrak yang sama yang dipakai app.py.
2. Menjalankan state machine aktuator (actuators.cpp) di atas mock Arduino.

schema.py di repo adalah sumber kebenaran. Notebook Colab memuat salinan
yang sama di sel %%writefile schema.py; kalau berbeda, uji ini gagal.
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
REPO = os.path.dirname(ROOT)
BUILD = os.path.join(HERE, "build")
NOTEBOOK = os.path.join(REPO, "SeismoPulse_v3_Stage3_Colab.ipynb")
SCHEMA_PATH = os.path.join(REPO, "schema.py")

failures = []


def report(ok, label, detail=""):
    print("%s | %-58s | %s" % ("PASS" if ok else "FAIL", label, detail))
    if not ok:
        failures.append(label)


def notebook_schema_body():
    if not os.path.exists(NOTEBOOK):
        return None
    with open(NOTEBOOK, encoding="utf-8") as handle:
        notebook = json.load(handle)
    for cell in notebook.get("cells", []):
        source = "".join(cell.get("source") or [])
        if source.startswith("%%writefile schema.py"):
            return source.split("\n", 1)[1]
    return None


def load_schema():
    import importlib.util

    spec = importlib.util.spec_from_file_location("sp_schema", SCHEMA_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check_notebook_sync():
    body = notebook_schema_body()
    if body is None:
        report(False, "sel %%writefile schema.py ada di notebook")
        return
    with open(SCHEMA_PATH, encoding="utf-8") as handle:
        repo_body = handle.read()
    report(body.strip() == repo_body.strip(), "schema.py repo == sel notebook")


def compile_and_run(name, sources, includes, output):
    cmd = ["g++", "-std=c++11", "-O1", "-Wall", "-Wextra"]
    for path in includes:
        cmd += ["-I", path]
    cmd += sources + ["-o", output]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(result.stdout)
        print(result.stderr)
        raise SystemExit("kompilasi %s gagal" % name)
    if result.stderr.strip():
        print(result.stderr.strip())
    return subprocess.run([output], capture_output=True, text=True)


def test_telemetry(schema):
    output = os.path.join(BUILD, "telemetry_test.exe")
    result = compile_and_run(
        "telemetry",
        [
            os.path.join(ROOT, "src", "telemetry.cpp"),
            os.path.join(HERE, "telemetry_main.cpp"),
        ],
        [os.path.join(ROOT, "src")],
        output,
    )
    if result.returncode != 0:
        print(result.stdout)
        raise SystemExit("telemetry_test gagal berjalan")

    artifact = schema.build_stub_artifact()
    model = artifact["model"]

    seen = 0
    for line in result.stdout.splitlines():
        if not line.strip():
            continue
        label, length, payload = line.split("\t")
        if label == "buffer_kecil":
            report(int(length) < 0, "buffer kecil ditolak (bukan terpotong)", length)
            continue

        seen += 1
        ok, reason = schema.validate_telemetry(json.loads(payload))
        report(ok, "schema.py menerima telemetri '%s'" % label, reason)
        if not ok:
            continue

        data = json.loads(payload)
        proba = model.predict_proba(schema.feature_vector(data))[0]
        mapping = dict(zip(artifact["classes"], (float(v) for v in proba)))
        status, confidence = schema.argmax_status(mapping, artifact["classes"])
        report(
            status in schema.CLASSES,
            "model stub memproses '%s'" % label,
            "%s p=%.3f" % (status, confidence),
        )

        if label == "normal":
            report("timestamp" in data, "field timestamp selalu ada")
            report(abs(data["timestamp"] - 1765363200.123) < 0.01,
                   "timestamp epoch dengan 3 desimal", repr(data["timestamp"]))
            report(data.get("pwm") == 200, "pwm 200 ikut terkirim")
            report(set(schema.FEATURES).issubset(data.keys()),
                   "12 fitur lengkap ada di payload")
            report("ts" not in data, "field lama 'ts' tidak dipakai")
            report("peak2peak_x" not in data and "ema_x" not in data,
                   "nama lama peak2peak/ema tidak dikirim")
        if label == "uptime":
            report("timestamp" in data and data["timestamp"] < 1_000_000_000,
                   "timestamp uptime saat NTP belum sinkron",
                   repr(data.get("timestamp")))
        if label == "dht_gagal":
            report(data.get("dht_ok") is False, "flag dht_ok:false ikut terkirim")
        if label == "locked":
            report(data.get("locked") is True, "flag locked:true terkirim")
            report(data.get("mode") == "LOCKED", "mode LOCKED terkirim")

    report(seen >= 5, "jumlah kasus telemetri diuji", seen)


def test_actuators():
    output = os.path.join(BUILD, "actuators_test.exe")
    mocks = os.path.join(HERE, "mock")
    result = compile_and_run(
        "actuators",
        [
            os.path.join(ROOT, "src", "actuators.cpp"),
            os.path.join(mocks, "mock_arduino.cpp"),
            os.path.join(HERE, "actuators_main.cpp"),
        ],
        [mocks, os.path.join(ROOT, "src"), os.path.join(ROOT, "include")],
        output,
    )
    print(result.stdout.strip())
    if result.returncode != 0:
        for line in result.stdout.splitlines():
            if line.startswith("FAIL"):
                failures.append(line)
    report(result.returncode == 0, "state machine aktuator (host)")


def main():
    os.makedirs(BUILD, exist_ok=True)
    check_notebook_sync()
    schema = load_schema()
    print("schema.py: %s" % SCHEMA_PATH)
    print()
    test_telemetry(schema)
    print()
    test_actuators()
    print()
    if failures:
        print("GAGAL: %d" % len(failures))
        return 1
    print("SEMUA UJI HOST LULUS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
