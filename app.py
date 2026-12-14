"""SeismoPulse - dashboard + inference (Streamlit, satu proses).

Menyatukan service inference (FR-5) dan dashboard (FR-6/FR-7/FR-8).
Dibaca dari environment:
    SP_BROKER, SP_PORT, SP_MODEL, SP_ALLOW_STUB, SP_GEMINI_MODEL,
    SP_ALLOW_KEY_INPUT
"""

import json
import os
import time

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import schema
from ai_assistant import _konteks_llm, _render_ai_assistant, generate_explanation
from mqtt_feed import ALLOW_STUB, BROKER, Feed, PORT, SIM_MODE, get_artifact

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
    _render_ai_assistant(feed, artifact)