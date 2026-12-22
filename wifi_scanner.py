#!/usr/bin/env python3
"""Desktop Wi-Fi RSSI mapper with host and ESP acquisition modes."""

import csv
import socket
import subprocess
import sys
import threading
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

from PySide6.QtCore import QObject, QTimer, Qt, Signal
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame,
    QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMainWindow,
    QMessageBox, QPushButton, QScrollArea, QSpinBox, QTabWidget, QVBoxLayout, QWidget,
)

from host_wifi import scan_networks
from protocol import decode_packet, encode_packet, make_packet
from survey import (
    WaypointGrid, floor_levels, fresh, guidance,
    rows_on_floor, valid_position,
)

try:
    import serial
    import serial.tools.list_ports
except ImportError:
    sys.exit("pyserial is required. Install it with: pip install pyserial")

try:
    import matplotlib
    matplotlib.use("QtAgg")
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
    from matplotlib.colors import Normalize
    from matplotlib.cm import ScalarMappable
except ImportError:
    sys.exit("matplotlib is required. Install it with: pip install matplotlib")


def detect_serial_ports():
    return [port.device for port in sorted(serial.tools.list_ports.comports(),
                                           key=lambda item: item.device)]


def guess_best_port():
    ports = serial.tools.list_ports.comports()
    words = ("CP210", "CH340", "CH910", "FTDI", "USB", "usbserial",
             "Silicon Labs", "wch.cn")
    for port in ports:
        description = f"{port.description} {port.manufacturer or ''} {port.hwid or ''}"
        if any(word.lower() in description.lower() for word in words):
            return port.device
    return ports[0].device if ports else None


def local_ip_address():
    """Best-effort LAN address of this computer, for the phone app to dial."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("8.8.8.8", 80))
            return probe.getsockname()[0] or "127.0.0.1"
    except OSError:
        return "127.0.0.1"


class UdpReceiver:
    """Non-blocking receiver for phone position and multi-ESP packets."""

    def __init__(self, port=5005):
        self.port = int(port)
        self.sock = None
        self.stop_event = threading.Event()
        self.thread = None
        self.lock = threading.Lock()
        self.devices = {}
        self.live_position = None
        self.position_address = None
        self.last_position_seq = -1
        self.on_packet = None

    def start(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("0.0.0.0", self.port))
        self.sock.settimeout(.25)
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        if self.sock:
            self.sock.close()
        if self.thread:
            self.thread.join(timeout=1)

    def _run(self):
        while not self.stop_event.is_set():
            try:
                raw, address = self.sock.recvfrom(8192)
            except (socket.timeout, OSError):
                continue
            try:
                packet = decode_packet(raw)
            except (ValueError, UnicodeError):
                continue
            packet["_received_ms"] = int(time.time() * 1000)
            if packet["type"] == "POSITION_UPDATE":
                xyz = tuple(packet.get("xyz", ()))
                with self.lock:
                    if packet["seq"] > self.last_position_seq and valid_position(xyz):
                        self.last_position_seq = packet["seq"]
                        self.live_position, self.position_address = packet, address
            if packet["type"] in ("SCAN_DATA", "DEVICE_HEARTBEAT"):
                self._device(packet, address)
            if self.on_packet:
                self.on_packet(packet, address)

    def _device(self, packet, address):
        with self.lock:
            item = self.devices.setdefault(
                packet["device_id"], {"last_seq": -1, "mode": "mobile"}
            )
            if packet["seq"] <= item["last_seq"]:
                return
            item.update(
                last_seq=packet["seq"], last_seen=time.time(), address=address,
                mode=packet.get("mode", item["mode"]),
                position=packet.get("position"),
                scans=item.get("scans", 0) + (packet["type"] == "SCAN_DATA"),
            )


class SerialReader:
    """Legacy SCAN_BEGIN/AP/SCAN_END parser with source metadata."""

    def __init__(self, port, baud=115200, device_id="USB-ESP",
                 mode="mobile", fixed_position=None):
        self.ser = serial.Serial(port, baud, timeout=1)
        self.device_id, self.mode = device_id, mode
        self.fixed_position = tuple(fixed_position) if valid_position(fixed_position) else None
        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.measurements = defaultdict(list)
        self.current_position = None
        self.selected_ap = None
        self.on_scan = None
        self.thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        self.ser.close()

    def set_position(self, x, y, z):
        with self.lock:
            self.current_position = (x, y, z)

    def configure(self, device_id, mode, fixed_position=None):
        with self.lock:
            self.device_id, self.mode = device_id, mode
            self.fixed_position = tuple(fixed_position) if valid_position(fixed_position) else None

    def get_snapshot(self):
        with self.lock:
            return {key: list(value) for key, value in self.measurements.items()}

    def add_scan(self, rows, position, stamp=None, source="serial"):
        if not valid_position(position):
            return 0
        stamp = time.time() if stamp is None else stamp
        with self.lock:
            for bssid, channel, rssi in rows:
                self.measurements[bssid].append({
                    "bssid": bssid, "x": position[0], "y": position[1], "z": position[2],
                    "channel": channel, "rssi": rssi, "timestamp": stamp,
                    "device_id": self.device_id, "mode": self.mode,
                    "position_source": source,
                })
        return len(rows)

    def _run(self):
        position, rows = None, []
        while not self.stop_event.is_set():
            try:
                raw = self.ser.readline()
                if not raw:
                    continue
                fields = raw.decode("utf-8", errors="ignore").strip().split(",")
                if fields[0] == "SCAN_BEGIN":
                    with self.lock:
                        position = (self.fixed_position if self.mode == "stationary"
                                    else self.current_position)
                    rows = []
                elif fields[0] == "AP" and len(fields) == 4:
                    try:
                        rows.append((fields[1].upper(), int(fields[2]), int(fields[3])))
                    except ValueError:
                        continue
                elif fields[0] == "SCAN_END":
                    count = self.add_scan(rows, position)
                    if count and self.on_scan:
                        self.on_scan(count, position)
                    position, rows = None, []
            except (ValueError, serial.SerialException):
                self.stop_event.set()


class HostWifiReader:
    """Poll the computer's own Wi-Fi adapter without an ESP device."""

    def __init__(self, on_scan, on_error, interval=0.25):
        self.on_scan, self.on_error = on_scan, on_error
        self.interval = interval
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        self.thread.join(timeout=2)

    def _run(self):
        last_error = None
        while not self.stop_event.is_set():
            try:
                readings = scan_networks()
                last_error = None
                self.on_scan(readings)
            except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
                error = str(exc)
                if error != last_error:
                    self.on_error(error)
                    last_error = error
            self.stop_event.wait(self.interval)

def access_point_rows(snapshot):
    """Summarise every access point for the CSV export."""
    rows = []
    for bssid in sorted(snapshot):
        readings = snapshot[bssid]
        if not readings:
            continue
        rssis = [row["rssi"] for row in readings]
        channels = [row.get("channel") for row in readings
                    if row.get("channel") not in (None, "")]
        ssids = [row.get("ssid") for row in readings if row.get("ssid")]
        positions = {(row["x"], row["y"], row["z"]) for row in readings}
        devices = {row.get("device_id", "USB-ESP") for row in readings}
        floors = sorted({round(float(row["z"]), 2) for row in readings})
        rows.append({
            "bssid": bssid,
            "ssid": ssids[-1] if ssids else "",
            "channel": max(set(channels), key=channels.count) if channels else "",
            "readings": len(readings),
            "positions": len(positions),
            "devices": len(devices),
            "floors": ";".join(f"{level:g}" for level in floors),
            "mean_rssi_dbm": round(sum(rssis) / len(rssis), 1),
            "min_rssi_dbm": min(rssis),
            "max_rssi_dbm": max(rssis),
            "first_seen": min(row["timestamp"] for row in readings),
            "last_seen": max(row["timestamp"] for row in readings),
            "x_m": round(sum(row["x"] for row in readings) / len(readings), 3),
            "y_m": round(sum(row["y"] for row in readings) / len(readings), 3),
            "z_m": round(sum(row["z"] for row in readings) / len(readings), 3),
        })
    return rows


def heatmap_rows(snapshot, steps=24):
    """IDW heat-map grid per floor, matching the live heat-map view."""
    readings = [row for values in snapshot.values() for row in values]
    rows = []
    for floor in sorted({round(float(row["z"]), 2) for row in readings}):
        layer = [row for row in readings if round(float(row["z"]), 2) == floor]
        if len(layer) < 3:
            continue
        points = np.array([[row["x"], row["y"]] for row in layer], dtype=float)
        values = np.array([row["rssi"] for row in layer], dtype=float)
        if np.unique(points, axis=0).shape[0] < 3:
            continue
        x_grid = np.linspace(points[:, 0].min(), points[:, 0].max(), steps)
        y_grid = np.linspace(points[:, 1].min(), points[:, 1].max(), steps)
        xx, yy = np.meshgrid(x_grid, y_grid)
        queries = np.column_stack((xx.ravel(), yy.ravel()))
        for (x, y), estimate in zip(queries, idw_estimates(points, values, queries)):
            rows.append({"floor_z": floor, "x_m": round(float(x), 4),
                         "y_m": round(float(y), 4),
                         "est_rssi_dbm": round(float(estimate), 1)})
    return rows


def save_csv(snapshot, path="wifi_map.csv"):
    """Write readings plus the access-point summary and heat-map grid.

    The readings block comes first so older readers keep working; the derived
    blocks follow after a blank line and a ``# section`` marker.
    """
    rows = [row for values in snapshot.values() for row in values]
    output = Path(path)
    extended = any(
        row.get("device_id") not in (None, "USB-ESP")
        or row.get("mode") == "stationary"
        or row.get("position_source") not in (None, "serial", "manual")
        for row in rows
    )
    named = any(row.get("ssid") for row in rows)
    fields = ["bssid", "x_m", "y_m", "z_m", "channel", "rssi_dbm", "unix_time"]
    if named:
        fields.append("ssid")
    if extended:
        fields += ["device_id", "device_mode", "position_source"]
    with output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(fields)
        for row in rows:
            values = [row["bssid"], row["x"], row["y"], row["z"],
                      row["channel"], row["rssi"], row["timestamp"]]
            if named:
                values.append(row.get("ssid", ""))
            if extended:
                values += [row.get("device_id", "USB-ESP"), row.get("mode", "mobile"),
                           row.get("position_source", "manual")]
            writer.writerow(values)
        ap_rows = access_point_rows(snapshot)
        if ap_rows:
            handle.write("\n# access_points\n")
            ap_writer = csv.DictWriter(handle, fieldnames=list(ap_rows[0]))
            ap_writer.writeheader()
            ap_writer.writerows(ap_rows)
        heat_rows = heatmap_rows(snapshot)
        if heat_rows:
            handle.write("\n# heatmap\n")
            heat_writer = csv.DictWriter(handle, fieldnames=list(heat_rows[0]))
            heat_writer.writeheader()
            heat_writer.writerows(heat_rows)
    return str(output.resolve())


def idw_estimates(points, values, queries, power=2, min_distance=0.08):
    """Inverse-distance weights via NumPy broadcasting.

    ``points`` is (N, 2), ``queries`` is (M, 2). Squared distances use
    ``np.sum((points[:, None, :] - queries[None, :, :]) ** 2, axis=2)``.
    """
    points = np.asarray(points, dtype=float)
    values = np.asarray(values, dtype=float)
    queries = np.asarray(queries, dtype=float)
    if points.size == 0 or queries.size == 0:
        return np.zeros(queries.shape[0], dtype=float)
    dist = np.sqrt(np.sum((points[:, None, :] - queries[None, :, :]) ** 2, axis=2))
    exact = dist < min_distance
    weights = 1.0 / np.maximum(dist, min_distance) ** power
    estimate = (weights * values[:, None]).sum(axis=0) / weights.sum(axis=0)
    if exact.any():
        counts = exact.sum(axis=0)
        summed = np.where(exact, values[:, None], 0.0).sum(axis=0)
        has_exact = counts > 0
        estimate = np.where(has_exact, summed / np.maximum(counts, 1), estimate)
    return estimate


class UiBridge(QObject):
    packet = Signal(object, object)
    host_scan = Signal(object)
    host_error = Signal(str)
    serial_scan = Signal(int, object)


class WiFiMapperApp(QMainWindow):
    MARKERS = ["o", "^", "s", "D", "v", "P", "X", "*", "<", ">"]

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Wi-Fi RSSI Mapper")
        self.resize(1280, 820)
        self.setMinimumSize(980, 650)
        self.reader = self.udp = self.host_reader = None
        self.position = None
        self.position_packet = None
        self.phone_address = None
        self.phone_last_seen = 0.0
        self.grid = self.target = None
        self.auto_waypoint_index = 0
        self.auto_readings_at_waypoint = 0
        self.wireless_measurements = defaultdict(list)
        self.device_configs = {}
        self.visual_control_sets = []
        self.status_blocks = []
        self.survey_state = "Idle"
        self.confirmed_events = set()
        self._last_plot_mono = 0.0
        self._plot_force = False
        self.bridge = UiBridge()
        self.bridge.packet.connect(self._packet)
        self.bridge.host_scan.connect(self._host_scan)
        self.bridge.host_error.connect(self._host_error)
        self.bridge.serial_scan.connect(self._serial_scan)
        self._build_ui()
        self.refresh_ports()
        self.plot_timer = QTimer(self)
        self.plot_timer.timeout.connect(self._update_plot)
        self.plot_timer.timeout.connect(self._update_connection_status)
        self.plot_timer.start(1000)

    def _build_ui(self):
        self.base_stylesheet = """
            QMainWindow, QWidget { background: #f4f6fa; color: #172033; font-size: 13px; }
            QFrame#header { background: #ffffff; border-bottom: 1px solid #dfe4ec; }
            QLabel#title { font-size: 22px; font-weight: 700; color: #14213d; }
            QLabel#subtitle, QLabel#muted { color: #657187; }
            QLabel#waypoint { font-size: 30px; font-weight: 800; color: #2558c7; }
            QLabel#status { font-size: 20px; font-weight: 700; }
            QLabel#endpoint { font-size: 17px; font-weight: 700; color: #14213d; }
            QGroupBox { background: #ffffff; border: 1px solid #dfe4ec; border-radius: 9px;
                        margin-top: 12px; padding: 14px 12px 12px; font-weight: 600; }
            QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 5px; }
            QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox { background: #ffffff;
                border: 1px solid #ccd4e0; border-radius: 8px; padding: 7px 9px; min-height: 22px; }
            QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {
                border: 1px solid #2558c7; }
            QPushButton { background: #ffffff; border: 1px solid #cbd4e1; border-radius: 9px;
                padding: 9px 15px; font-weight: 600; min-height: 20px; }
            QPushButton:hover { background: #edf2f8; border-color: #9aabc2; }
            QPushButton#primary { background: #2558c7; color: white; border-color: #2558c7; }
            QPushButton#primary:hover { background: #1d49a8; }
            QPushButton:pressed { padding-top: 10px; padding-bottom: 8px; }
            QPushButton:disabled { color: #9aa5b5; background: #edf0f4; }
            QTabWidget::pane { border: 0; }
            QTabBar::tab { background: transparent; padding: 11px 20px; color: #657187;
                           border-radius: 8px 8px 0 0; }
            QTabBar::tab:selected { color: #2558c7; border-bottom: 2px solid #2558c7;
                                    font-weight: 700; }
            QStatusBar { background: #ffffff; color: #657187; border-top: 1px solid #dfe4ec; }
        """
        self.dark_mode = False
        self._apply_theme()
        central = QWidget()
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        header = QFrame()
        header.setObjectName("header")
        header_layout = QHBoxLayout(header)
        title_box = QVBoxLayout()
        title = QLabel("Wi-Fi RSSI Mapper")
        title.setObjectName("title")
        subtitle = QLabel("Capture and map nearby access-point signal strength")
        subtitle.setObjectName("subtitle")
        title_box.addWidget(title)
        title_box.addWidget(subtitle)
        header_layout.addLayout(title_box)
        header_layout.addStretch()
        self.ip_label = QLabel("")
        self.ip_label.setObjectName("endpoint")
        header_layout.addWidget(self.ip_label)
        header_layout.addWidget(QLabel("Collection source"))
        self.source_combo = QComboBox()
        self.source_combo.addItems(["Computer Wi-Fi adapter", "ESP8266 / ESP32 (USB)"])
        self.source_combo.currentIndexChanged.connect(self._source_changed)
        header_layout.addWidget(self.source_combo)
        self.theme_btn = QPushButton("Dark mode")
        self.theme_btn.clicked.connect(self._toggle_theme)
        header_layout.addWidget(self.theme_btn)
        outer.addWidget(header)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_map_page(), "Live map")
        self.tabs.addTab(self._build_survey_page(), "Android survey")
        self.tabs.addTab(self._build_local_survey_page(), "No Android survey")
        self.tabs.currentChanged.connect(self._on_tab_changed)
        outer.addWidget(self.tabs)
        self.setCentralWidget(central)
        self.statusBar().showMessage("Ready")
        self._source_changed()
        self._update_connection_status()

    def _toggle_theme(self):
        self.dark_mode = not self.dark_mode
        self._apply_theme()

    def _apply_theme(self):
        palette = {
            "#f4f6fa": "#171b24", "#ffffff": "#232936",
            "#172033": "#e5e9f0", "#14213d": "#f1f4f8",
            "#657187": "#aeb8c8", "#dfe4ec": "#3b4555",
            "#ccd4e0": "#4a5669", "#cbd4e1": "#4a5669",
            "#edf2f8": "#30394a", "#2558c7": "#4d83ff",
            "#1d49a8": "#3568db",
        }
        stylesheet = self.base_stylesheet
        if self.dark_mode:
            for light, dark in palette.items():
                stylesheet = stylesheet.replace(light, dark)
        self.setStyleSheet(stylesheet)
        if hasattr(self, "theme_btn"):
            self.theme_btn.setText("Light mode" if self.dark_mode else "Dark mode")
        if hasattr(self, "fig"):
            bg = "#171b24" if self.dark_mode else "white"
            fg = "#e5e9f0" if self.dark_mode else "#172033"
            panel = "#232936" if self.dark_mode else "white"
            border = "#3b4555" if self.dark_mode else "#dfe4ec"
            self.plot_panel.setStyleSheet(
                f"QFrame {{ background: {panel}; border: 1px solid {border}; border-radius: 9px; }}"
            )
            self.fig.set_facecolor(bg)
            self.ax.set_facecolor(bg)
            self.plot_summary.setStyleSheet(f"color: {fg};")
            self.canvas.draw_idle()

    def _build_map_page(self):
        page = QWidget()
        layout = QHBoxLayout(page)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(14)
        controls = QWidget()
        controls.setMinimumWidth(280)
        controls.setMaximumWidth(340)
        form = QVBoxLayout(controls)
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(8)

        source_box = QGroupBox("Connection")
        source_layout = QVBoxLayout(source_box)
        self.host_btn = QPushButton("Start computer scan")
        self.host_btn.setObjectName("primary")
        self.host_btn.clicked.connect(self._toggle_host)
        self.serial_box = QWidget()
        serial_form = QFormLayout(self.serial_box)
        serial_form.setContentsMargins(0, 0, 0, 0)
        self.port_combo = QComboBox()
        refresh_btn = QPushButton("Refresh ports")
        refresh_btn.clicked.connect(self.refresh_ports)
        port_row = QHBoxLayout()
        port_row.addWidget(self.port_combo, 1)
        port_row.addWidget(refresh_btn)
        serial_form.addRow("Serial port", port_row)
        self.baud = QSpinBox()
        self.baud.setRange(1200, 2000000)
        self.baud.setValue(115200)
        serial_form.addRow("Baud rate", self.baud)
        self.serial_btn = QPushButton("Connect ESP")
        self.serial_btn.setObjectName("primary")
        self.serial_btn.clicked.connect(self._toggle_serial)
        source_layout.addWidget(self.host_btn)
        source_layout.addWidget(self.serial_box)
        source_layout.addWidget(self.serial_btn)
        self.host_hint = QLabel(
            "Uses the computer's Wi-Fi adapter. Signal values from OS tools may be estimates."
        )
        self.host_hint.setWordWrap(True)
        self.host_hint.setObjectName("muted")
        source_layout.addWidget(self.host_hint)
        self.host_interval = QDoubleSpinBox()
        self.host_interval.setRange(0, 30)
        self.host_interval.setDecimals(2)
        self.host_interval.setSingleStep(0.25)
        self.host_interval.setValue(0.25)
        self.host_interval.setSuffix(" s")
        source_layout.addWidget(QLabel("Pause after each computer scan"))
        source_layout.addWidget(self.host_interval)
        form.addWidget(source_box)

        position_box = QGroupBox("Measurement position (metres)")
        position_form = QFormLayout(position_box)
        self.coords = []
        for axis in ("X", "Y", "Z"):
            field = QDoubleSpinBox()
            field.setRange(-10000, 10000)
            field.setDecimals(3)
            field.setValue(0)
            position_form.addRow(axis, field)
            self.coords.append(field)
        mark = QPushButton("Mark position")
        mark.clicked.connect(self._mark)
        position_form.addRow(mark)
        form.addWidget(position_box)

        filter_box = QGroupBox("View")
        filter_form = QFormLayout(filter_box)
        self.ap_combo = QComboBox()
        self.ap_combo.addItem("All access points", "ALL")
        self.ap_combo.currentIndexChanged.connect(lambda: self._visual_controls_changed(self.ap_combo))
        filter_form.addRow("Filter", self.ap_combo)
        self.plot_mode = QComboBox()
        self.plot_mode.addItem("Signal strength heatmap", "heatmap")
        self.plot_mode.addItem("Access points", "aps")
        self.plot_mode.currentIndexChanged.connect(lambda: self._visual_controls_changed(self.plot_mode))
        filter_form.addRow("Visualization", self.plot_mode)
        self.floor_combo = QComboBox()
        self.floor_combo.addItem("All floors", None)
        self.floor_combo.currentIndexChanged.connect(lambda: self._visual_controls_changed(self.floor_combo))
        filter_form.addRow("Floor", self.floor_combo)
        self._register_visual_controls(self.ap_combo, self.plot_mode, self.floor_combo)
        save_btn = QPushButton("Export CSV")
        figure_btn = QPushButton("Export survey figure")
        figure_btn.clicked.connect(self._export_figure)
        recover_btn = QPushButton("Recover readings from dump")
        recover_btn.clicked.connect(self._recover_dump)
        save_btn.clicked.connect(self._save)
        filter_form.addRow(save_btn)
        filter_form.addRow(figure_btn)
        filter_form.addRow(recover_btn)
        form.addWidget(filter_box)
        form.addStretch()

        plot_panel = QFrame()
        self.plot_panel = plot_panel
        plot_panel.setStyleSheet("QFrame { background: white; border: 1px solid #dfe4ec; border-radius: 9px; }")
        plot_layout = QVBoxLayout(plot_panel)
        self.plot_summary = QLabel("No readings yet")
        self.plot_summary.setContentsMargins(8, 4, 8, 0)
        self.fig = plt.Figure(figsize=(8, 6), dpi=100, facecolor="white")
        self.ax = self.fig.add_subplot(111, projection="3d")
        self.norm = Normalize(vmin=-100, vmax=-30)
        scalar = ScalarMappable(norm=self.norm, cmap="turbo")
        scalar.set_array([])
        self.fig.colorbar(scalar, ax=self.ax, pad=.12, shrink=.78).set_label("RSSI (dBm)")
        self.canvas = FigureCanvasQTAgg(self.fig)
        plot_layout.addWidget(self.plot_summary)
        plot_layout.addWidget(self.canvas, 1)
        layout.addWidget(controls)
        layout.addWidget(plot_panel, 1)
        self._source_changed()
        return page

    def _build_survey_page(self):
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(20, 18, 20, 20)
        layout.setSpacing(14)
        intro = QLabel(
            "Positions come from the phone over UDP. Signal readings come from the "
            "collection source in the header: the computer Wi-Fi adapter, a USB or "
            "Wi-Fi ESP, or the phone itself."
        )
        intro.setWordWrap(True)
        intro.setObjectName("muted")
        layout.addWidget(intro)
        self._add_tab_visual_controls(layout)
        self.survey_method = 0
        layout.addWidget(self._connection_box())
        config = QGroupBox("Survey area")
        grid = QGridLayout(config)
        self.grid_fields = {}
        for col, (label, key, value) in enumerate((
            ("Width (m)", "width", 5), ("Length (m)", "length", 5),
            ("Height (m)", "height", 2.5), ("Spacing (m)", "spacing", 1),
            ("UDP port", "port", 5005),
        )):
            field = QDoubleSpinBox() if key != "port" else QSpinBox()
            if key == "port":
                field.setRange(1, 65535)
                field.valueChanged.connect(self._port_changed)
            else:
                field.setRange(0.01 if key == "spacing" else 0, 10000)
                field.setDecimals(2)
            field.setValue(value)
            self.grid_fields[key] = field
            grid.addWidget(QLabel(label), 0, col)
            grid.addWidget(field, 1, col)
        layout.addWidget(config)

        device_box = QGroupBox("ESP scanner configuration")
        device_form = QFormLayout(device_box)
        self.device_id = QLineEdit("USB-ESP")
        self.device_mode = QComboBox()
        self.device_mode.addItems(["mobile", "stationary"])
        self.fixed_coords = []
        fixed_row = QHBoxLayout()
        for _axis in ("X", "Y", "Z"):
            field = QDoubleSpinBox()
            field.setRange(-10000, 10000)
            field.setDecimals(3)
            self.fixed_coords.append(field)
            fixed_row.addWidget(field)
        device_form.addRow("Device ID", self.device_id)
        device_form.addRow("ESP position mode", self.device_mode)
        device_form.addRow("Fixed XYZ (stationary)", fixed_row)
        apply_device = QPushButton("Apply scanner settings")
        apply_device.clicked.connect(self._apply_scanner_config)
        device_form.addRow(apply_device)
        self.android_device_box = device_box
        layout.addWidget(device_box)
        self.android_source_hint = QLabel("")
        self.android_source_hint.setWordWrap(True)
        self.android_source_hint.setObjectName("muted")
        layout.addWidget(self.android_source_hint)

        actions = QHBoxLayout()
        for text, action, primary in (
            ("Generate grid", self._grid, False),
            ("Start", lambda: self._state("Running"), True),
            ("Pause", lambda: self._state("Paused"), False),
            ("Resume", lambda: self._state("Running"), False),
            ("Stop", lambda: self._state("Idle"), False),
        ):
            button = QPushButton(text)
            if primary:
                button.setObjectName("primary")
            button.clicked.connect(action)
            actions.addWidget(button)
        actions.addStretch()
        layout.addLayout(actions)
        block = self._status_block()
        caption = QLabel("Current waypoint")
        caption.setObjectName("muted")
        layout.addWidget(caption)
        layout.addWidget(block["waypoint"])
        layout.addWidget(block["survey"])
        layout.addWidget(block["guidance"])
        layout.addWidget(block["device"])
        export = QPushButton("Export CSV")
        export.clicked.connect(self._save)
        layout.addWidget(export)
        layout.addStretch()
        return self._scroll_page(content)

    def _connection_box(self):
        """The address the phone app dials, plus a live listening/connected state."""
        box = QGroupBox("Phone connection")
        form = QFormLayout(box)
        self.conn_target = QLabel("—")
        self.conn_target.setObjectName("endpoint")
        self.conn_target.setWordWrap(True)
        self.conn_status = QLabel("Not listening yet.")
        self.conn_status.setWordWrap(True)
        self.conn_status.setObjectName("muted")
        self.conn_btn = QPushButton("Start listening")
        self.conn_btn.setObjectName("primary")
        self.conn_btn.clicked.connect(self._toggle_listen)
        form.addRow("Enter in the phone app", self.conn_target)
        form.addRow("Status", self.conn_status)
        form.addRow(self.conn_btn)
        hint = QLabel(
            "The computer listens and the phone only needs the address and port above. "
            "Both devices must be on the same Wi-Fi network."
        )
        hint.setWordWrap(True)
        hint.setObjectName("muted")
        form.addRow(hint)
        return box

    def _status_block(self):
        """Build one survey page's status column; each page keeps its own copy."""
        waypoint = QLabel("—")
        waypoint.setObjectName("waypoint")
        survey = QLabel("Idle")
        survey.setObjectName("status")
        guidance = QLabel("Generate a grid to begin.")
        guidance.setWordWrap(True)
        device = QLabel("ESP scanners: none | Android: disconnected")
        device.setObjectName("muted")
        block = {"waypoint": waypoint, "survey": survey,
                 "guidance": guidance, "device": device}
        self.status_blocks.append(block)
        return block

    def _set_status(self, key, text):
        for block in self.status_blocks:
            block[key].setText(text)

    def _build_local_survey_page(self):
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(20, 18, 20, 20)
        intro = QLabel(
            "Survey using the computer Wi-Fi adapter or a USB ESP32/ESP8266. "
            "For stationary surveying, enter the laptop or ESP position once and scans "
            "repeat there. For mobile surveying, carry the scanner through the displayed "
            "coordinates; the survey advances after the selected number of scans."
        )
        intro.setWordWrap(True)
        intro.setObjectName("muted")
        layout.addWidget(intro)
        self._add_tab_visual_controls(layout)
        self.survey_method = 1
        auto_box = QGroupBox("Local automatic survey")
        form = QFormLayout(auto_box)
        self.auto_mode = QComboBox()
        self.auto_mode.addItem("Mobile — follow generated waypoints", "mobile")
        self.auto_mode.addItem("Stationary — stay at one XYZ position", "stationary")
        self.auto_mode.currentIndexChanged.connect(self._local_mode_changed)
        self.auto_reads = QSpinBox()
        self.auto_reads.setRange(1, 100)
        self.auto_reads.setValue(3)
        form.addRow("Scanner movement", self.auto_mode)
        form.addRow("Scans at each waypoint", self.auto_reads)
        self.local_fixed_coords = []
        fixed_widget = QWidget()
        fixed_row = QHBoxLayout(fixed_widget)
        fixed_row.setContentsMargins(0, 0, 0, 0)
        for axis in ("X", "Y", "Z"):
            field = QDoubleSpinBox()
            field.setRange(-10000, 10000)
            field.setDecimals(3)
            self.local_fixed_coords.append(field)
            fixed_row.addWidget(field)
        form.addRow("Stationary position (m)", fixed_widget)
        self.local_fixed_widget = fixed_widget
        self._local_mode_changed()
        layout.addWidget(auto_box)
        actions = QHBoxLayout()
        for label, state in (("Generate grid", None), ("Start", "Running"),
                             ("Pause", "Paused"), ("Resume", "Running"), ("Stop", "Idle")):
            button = QPushButton(label)
            if state == "Running":
                button.setObjectName("primary")
            button.clicked.connect(self._grid if state is None else lambda checked=False, s=state: self._state(s))
            actions.addWidget(button)
        actions.addStretch()
        layout.addLayout(actions)
        block = self._status_block()
        caption = QLabel("Current waypoint")
        caption.setObjectName("muted")
        layout.addWidget(caption)
        layout.addWidget(block["waypoint"])
        layout.addWidget(block["survey"])
        layout.addWidget(block["guidance"])
        layout.addWidget(block["device"])
        export = QPushButton("Export CSV")
        export.clicked.connect(self._save)
        layout.addWidget(export)
        layout.addStretch()
        return self._scroll_page(content)

    @staticmethod
    def _scroll_page(content):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(content)
        return scroll

    def _add_tab_visual_controls(self, layout):
        box = QGroupBox("3D map visualization")
        form = QFormLayout(box)
        ap = QComboBox()
        ap.addItem("All access points", "ALL")
        mode = QComboBox()
        mode.addItem("Signal strength heatmap", "heatmap")
        mode.addItem("Access points", "aps")
        floor = QComboBox()
        floor.addItem("All floors", None)
        for label, control in (("Access point", ap), ("View", mode), ("Floor", floor)):
            form.addRow(label, control)
        self._register_visual_controls(ap, mode, floor)
        hint = QLabel("These controls also update the Live map. Estimated coverage is shown as translucent color; measured samples have outlined markers.")
        hint.setWordWrap(True)
        hint.setObjectName("muted")
        form.addRow(hint)
        show_map = QPushButton("Open Live map")
        show_map.clicked.connect(self._open_live_map)
        form.addRow(show_map)
        layout.addWidget(box)

    def _register_visual_controls(self, ap, mode, floor):
        controls = (ap, mode, floor)
        self.visual_control_sets.append(controls)
        for widget in controls:
            widget.currentIndexChanged.connect(
                lambda _index, source=widget: self._visual_controls_changed(source)
            )

    def _visual_controls_changed(self, source):
        source_set = next((items for items in self.visual_control_sets if source in items), None)
        if source_set is None:
            return
        for items in self.visual_control_sets:
            if items is source_set:
                continue
            for source_widget, target_widget in zip(source_set, items):
                target_widget.blockSignals(True)
                if source_widget is source_set[0]:
                    target_widget.setCurrentIndex(max(0, target_widget.findData(source_widget.currentData())))
                elif source_widget is source_set[1]:
                    target_widget.setCurrentIndex(max(0, target_widget.findData(source_widget.currentData())))
                else:
                    target_widget.setCurrentIndex(max(0, target_widget.findData(source_widget.currentData())))
                target_widget.blockSignals(False)
        self._update_plot()

    def _sync_visual_combo_items(self):
        if not self.visual_control_sets:
            return
        primary = self.visual_control_sets[0]
        for controls in self.visual_control_sets[1:]:
            for source, target in zip(primary, controls):
                selected = target.currentData()
                target.blockSignals(True)
                target.clear()
                for index in range(source.count()):
                    target.addItem(source.itemText(index), source.itemData(index))
                target.setCurrentIndex(max(0, target.findData(selected)))
                target.blockSignals(False)

    def _local_mode_changed(self, *_):
        if hasattr(self, "local_fixed_widget"):
            self.local_fixed_widget.setVisible(self.auto_mode.currentData() == "stationary")

    def _source_changed(self, *_):
        host_mode = self.source_combo.currentIndex() == 0
        self.source_combo.setEnabled(not self.host_reader and not self.reader)
        self.host_btn.setVisible(host_mode)
        self.host_hint.setVisible(host_mode)
        self.serial_box.setVisible(not host_mode)
        self.serial_btn.setVisible(not host_mode)
        if hasattr(self, "android_device_box"):
            self.android_device_box.setVisible(not host_mode)
        if hasattr(self, "android_source_hint"):
            self.android_source_hint.setText(
                "Scans come from the computer's Wi-Fi adapter and are stored at the "
                "phone's live position."
                if host_mode else
                "Scans come from the connected ESP and are stored at the phone's live "
                "position."
            )

    def refresh_ports(self):
        ports = detect_serial_ports()
        selected = guess_best_port()
        self.port_combo.clear()
        self.port_combo.addItems(ports or ["(none)"])
        if selected in ports:
            self.port_combo.setCurrentText(selected)

    def _toggle_host(self):
        if self.host_reader:
            self.host_reader.stop()
            self.host_reader = None
            self.host_btn.setText("Start computer scan")
            self.source_combo.setEnabled(True)
            self.statusBar().showMessage("Computer Wi-Fi scan stopped")
            return
        self.host_reader = HostWifiReader(
            lambda readings: self.bridge.host_scan.emit(readings),
            lambda error: self.bridge.host_error.emit(error),
            interval=self.host_interval.value(),
        )
        self.host_reader.start()
        self.source_combo.setEnabled(False)
        self.host_btn.setText("Stop computer scan")
        self.statusBar().showMessage("Scanning with computer Wi-Fi adapter")

    def _scan_position(self):
        """Where the current computer sweep belongs, or None when it cannot be placed.

        A running Android survey stores sweeps at the phone's live position, so the
        computer and the phone are treated as one moving scanner.
        """
        if self.survey_method == 0 and self.survey_state == "Running":
            if not self.position_packet or not fresh(self.position_packet, max_age_ms=2000):
                return None
            return tuple(self.position_packet["xyz"])
        position = self._automatic_position()
        if position is None:
            position = tuple(field.value() for field in self.coords)
        return position

    def _host_scan(self, readings):
        position = self._scan_position()
        if position is None:
            self.statusBar().showMessage(
                "Computer Wi-Fi sweep held: waiting for a live Android position"
            )
            return
        stamp = time.time()
        for reading in readings:
            self.wireless_measurements[reading["bssid"]].append({
                "bssid": reading["bssid"], "x": position[0], "y": position[1],
                "z": position[2], "channel": reading["channel"], "rssi": reading["rssi"],
                "timestamp": stamp, "device_id": "COMPUTER-WIFI", "mode": "host",
                "position_source": "computer-wifi", "ssid": reading.get("ssid", ""),
            })
        self.statusBar().showMessage(
            f"Computer Wi-Fi: captured {len(readings)} access points at "
            f"({position[0]:.2f}, {position[1]:.2f}, {position[2]:.2f}) m"
        )
        if (self.survey_state == "Running" and self.survey_method == 1
                and self.auto_mode.currentData() == "mobile"):
            self._auto_batch_complete()
        self._update_plot()

    def _host_error(self, error):
        self.statusBar().showMessage(f"Computer Wi-Fi scan unavailable: {error}")

    def _toggle_serial(self):
        if self.reader:
            self._disconnect()
            return
        try:
            port = self.port_combo.currentText()
            if not port or port == "(none)":
                raise ValueError("No serial port is available.")
            self.reader = SerialReader(
                port, self.baud.value(), self.device_id.text().strip() or "USB-ESP",
                self.device_mode.currentText(), self._fixed_position(),
            )
        except (ValueError, serial.SerialException) as exc:
            QMessageBox.critical(self, "Serial connection failed", str(exc))
            return
        self.reader.on_scan = lambda count, position: self.bridge.serial_scan.emit(count, position)
        self.reader.start()
        self.source_combo.setEnabled(False)
        self.serial_btn.setText("Disconnect ESP")
        self._update_plot()

    def _serial_scan(self, count, position):
        self.statusBar().showMessage(f"ESP scan: {count} access points at {position}")
        if (self.survey_state == "Running" and self.survey_method == 1
                and self.auto_mode.currentData() == "mobile"):
            self._auto_batch_complete()

    def _disconnect(self):
        if self.reader:
            self.reader.stop()
            self.reader = None
        self.serial_btn.setText("Connect ESP")
        self.source_combo.setEnabled(not self.host_reader)

    def _fixed_position(self):
        return tuple(field.value() for field in self.fixed_coords)

    def _apply_scanner_config(self):
        device_id = self.device_id.text().strip() or "ESP"
        mode = self.device_mode.currentText()
        fixed = self._fixed_position()
        self.device_configs[device_id] = {"mode": mode, "position": fixed}
        if self.reader:
            self.reader.configure(device_id, mode, fixed)
        self.statusBar().showMessage(f"Configured {device_id} as {mode}")

    def _packet(self, packet, address):
        if packet["type"] in ("POSITION_UPDATE", "WAYPOINT_MARK"):
            self.phone_address = address
            self.phone_last_seen = time.time()
        if packet["type"] == "POSITION_UPDATE" and valid_position(packet.get("xyz")):
            self.position = tuple(packet["xyz"])
            self.position_packet = packet
            for field, value in zip(self.coords, self.position):
                field.setValue(value)
        elif packet["type"] == "WAYPOINT_MARK":
            self._confirm(packet)
        elif packet["type"] == "SCAN_DATA":
            self._wireless_scan(packet)
        self._refresh_phone_status()
        self._guide()
        self._update_plot()

    def _wireless_scan(self, packet):
        if not isinstance(packet.get("aps"), list):
            return
        device_id = packet["device_id"]
        configured = self.device_configs.get(device_id, {})
        mode = configured.get("mode", packet.get("mode", "mobile"))
        position = configured.get("position") if mode == "stationary" else None
        source = "stationary-fixed" if mode == "stationary" else "android-live"
        if position is None and mode == "stationary":
            position = tuple(packet.get("position", ()))
        if position is None:
            with self.udp.lock:
                live = dict(self.udp.live_position) if self.udp.live_position else None
            if not live or not fresh(live):
                return
            position = tuple(live["xyz"])
        rows = []
        for ap in packet["aps"]:
            try:
                rows.append((str(ap["bssid"]).upper(), int(ap["channel"]),
                             int(ap["rssi"]), str(ap.get("ssid", "") or "")))
            except (KeyError, TypeError, ValueError):
                continue
        if not valid_position(position):
            return
        stamp = packet.get("_received_ms", int(time.time() * 1000)) / 1000.0
        for bssid, channel, rssi, ssid in rows:
            self.wireless_measurements[bssid].append({
                "bssid": bssid, "x": position[0], "y": position[1], "z": position[2],
                "channel": channel, "rssi": rssi, "timestamp": stamp,
                "device_id": device_id, "mode": mode, "position_source": source,
                "ssid": ssid,
            })

    def _grid(self):
        try:
            self.grid = WaypointGrid(*(
                self.grid_fields[key].value()
                for key in ("width", "length", "height", "spacing")
            ))
            self.confirmed_events.clear()
            self.auto_waypoint_index = 0
            self.auto_readings_at_waypoint = 0
            self._guide()
            self.statusBar().showMessage(f"Generated {len(self.grid.waypoints)} waypoints")
        except ValueError as exc:
            QMessageBox.critical(self, "Invalid survey grid", str(exc))

    def _ensure_udp(self, quiet=False):
        if self.udp:
            return True
        try:
            self.udp = UdpReceiver(port=self.grid_fields["port"].value())
            self.udp.on_packet = lambda packet, address: self.bridge.packet.emit(packet, address)
            self.udp.start()
            self.statusBar().showMessage(f"UDP listening on port {self.udp.port}")
            self._update_connection_status()
            return True
        except (OSError, ValueError) as exc:
            if quiet:
                self.statusBar().showMessage(f"UDP receiver failed: {exc}")
            else:
                QMessageBox.critical(self, "UDP receiver failed", str(exc))
            self.udp = None
            return False

    def _toggle_listen(self):
        if self.udp:
            self.udp.stop()
            self.udp = None
            self.phone_address = None
            self.phone_last_seen = 0.0
            self.statusBar().showMessage("Stopped listening for the phone")
        else:
            self._ensure_udp()
        self._update_connection_status()

    def _port_changed(self, *_):
        """Keep the advertised port in step with the field after listening started."""
        if not self.udp:
            return
        port = self.grid_fields["port"].value()
        if port == self.udp.port:
            return
        self.udp.stop()
        self.udp = None
        self._ensure_udp(quiet=True)

    def _update_connection_status(self, *_):
        address = local_ip_address()
        if hasattr(self, "ip_label"):
            if address == "127.0.0.1":
                self.ip_label.setText("No LAN address — join a Wi-Fi network")
            else:
                self.ip_label.setText(f"This computer: {address}")
        if hasattr(self, "conn_status"):
            self.conn_target.setText(
                f"{address}   ·   port {self.grid_fields['port'].value()}"
            )
        self._refresh_phone_status()

    def _refresh_phone_status(self):
        if not hasattr(self, "conn_status"):
            return
        if not self.udp:
            self.conn_status.setText("Not listening yet.")
            self.conn_btn.setText("Start listening")
            self._set_status("device", self._device_text())
            return
        self.conn_btn.setText("Stop listening")
        age = time.time() - self.phone_last_seen if self.phone_last_seen else None
        if age is not None and age < 5:
            host, source_port = self.phone_address
            self.conn_status.setText(
                f"Phone connected from {host}:{source_port} · last packet {age:.0f} s ago"
            )
        elif age is not None:
            self.conn_status.setText(
                f"Listening on port {self.udp.port} · phone last seen {age:.0f} s ago"
            )
        else:
            self.conn_status.setText(f"Listening on port {self.udp.port} · waiting for the phone")
        self._set_status("device", self._device_text())

    def _device_text(self):
        if not self.udp:
            return "ESP scanners: none | Android: disconnected"
        with self.udp.lock:
            devices = dict(self.udp.devices)
        labels = [
            f"{key}: {'Connected' if time.time() - value.get('last_seen', 0) < 5 else 'Disconnected'}"
            for key, value in devices.items()
        ]
        android = "disconnected"
        if self.phone_last_seen and time.time() - self.phone_last_seen < 5:
            android = f"connected ({self.phone_address[0]}:{self.phone_address[1]})"
        return ("ESP scanners: " + (", ".join(labels) or "none")
                + f" | Android: {android}")

    def _state(self, state):
        if state == "Running":
            if not self.grid:
                self._grid()
            if not self.grid:
                return
            if self.survey_method == 0:
                if not self._ensure_udp():
                    return
                if self.source_combo.currentIndex() == 0 and not self.host_reader:
                    self._toggle_host()
            else:
                if self.source_combo.currentIndex() == 0 and not self.host_reader:
                    self._toggle_host()
                if self.source_combo.currentIndex() == 1 and not self.reader:
                    QMessageBox.information(self, "Connect ESP", "Connect the USB ESP scanner on the Live map tab, then start the survey.")
                    return
                self.auto_waypoint_index = 0
                self.auto_readings_at_waypoint = 0
                if self.auto_mode.currentData() == "stationary":
                    self.position = tuple(field.value() for field in self.local_fixed_coords)
                    for field, value in zip(self.coords, self.position):
                        field.setValue(value)
                    if self.reader:
                        self.reader.configure(
                            self.device_id.text().strip() or "USB-ESP", "stationary", self.position
                        )
                elif self.reader:
                    self.reader.configure(
                        self.device_id.text().strip() or "USB-ESP", "mobile", None
                    )
        self.survey_state = state
        self._set_status("survey", state)
        if (self.survey_state == "Running" and self.survey_method == 1
                and self.auto_mode.currentData() == "mobile"):
            self._show_auto_target()
        else:
            self._guide()

    def _automatic_position(self):
        if self.survey_state != "Running" or self.survey_method != 1:
            return None
        if self.auto_mode.currentData() == "stationary":
            return tuple(field.value() for field in self.local_fixed_coords)
        if not self.grid:
            return None
        return self.grid.waypoints[min(self.auto_waypoint_index, len(self.grid.waypoints)-1)]["position"]

    def _auto_batch_complete(self):
        if (not self.grid or self.survey_state != "Running"
                or self.survey_method != 1
                or self.auto_mode.currentData() != "mobile"):
            return
        self.auto_readings_at_waypoint += 1
        waypoint_finished = False
        if self.auto_readings_at_waypoint >= self.auto_reads.value():
            self.auto_readings_at_waypoint = 0
            self.auto_waypoint_index += 1
            waypoint_finished = True
        if waypoint_finished:
            self._autosave_checkpoint()
        if self.auto_waypoint_index >= len(self.grid.waypoints):
            self._state("Complete")
        else:
            self._show_auto_target()

    def _show_auto_target(self):
        if not self.grid or self.auto_waypoint_index >= len(self.grid.waypoints):
            return
        item = self.grid.waypoints[self.auto_waypoint_index]
        self.position = item["position"]
        for field, value in zip(self.coords, self.position):
            field.setValue(value)
        self._set_status("waypoint", item["id"])
        self._set_status(
            "guidance",
            f"Go to {item['id']} at {item['position']} m · scan batch "
            f"{self.auto_readings_at_waypoint + 1}/{self.auto_reads.value()} · "
            f"coordinate {self.auto_waypoint_index + 1}/{len(self.grid.waypoints)}"
        )
        if self.reader:
            self.reader.set_position(*self.position)
        self.grid.mark(item["id"])

    def _guide(self):
        if not self.grid:
            return
        self.target = self.grid.next_target(self.position)
        if not self.target:
            self._set_status("survey", "Complete")
            self._set_status("waypoint", "—")
            self._set_status("guidance", "Survey complete")
            return
        info = guidance(self.position, self.target["position"])
        self._set_status("waypoint", self.target["id"])
        step = ("position unknown" if info["distance_m"] is None else
                f"{info['distance_m']} m away  ·  {info['direction']} "
                f"{info['suggested_distance_m']} m")
        self._set_status(
            "guidance",
            f"Next: {self.target['id']} at {self.target['position']} m  ·  "
            f"{step}  ·  "
            f"{self.grid.visited_count}/{len(self.grid.waypoints)} complete"
        )
        self._send_guidance(info)

    def _send_guidance(self, info):
        if not self.udp or not self.udp.position_address or not self.target:
            return
        packet = make_packet(
            "NEXT_WAYPOINT", "computer", int(time.time() * 1000),
            waypoint_id=self.target["id"], target_xyz=self.target["position"],
            guidance=info, progress=self.grid.visited_count,
            remaining=self.grid.remaining_count, status=self.survey_state,
        )
        try:
            self.udp.sock.sendto(encode_packet(packet), self.udp.position_address)
        except OSError:
            self.statusBar().showMessage("Could not send waypoint guidance to Android")

    def _confirm(self, packet):
        if (self.survey_state != "Running" or not self.target
                or packet.get("waypoint_id") != self.target["id"] or not fresh(packet)):
            return
        event = packet.get("event_id")
        if not event or event in self.confirmed_events:
            return
        self.confirmed_events.add(event)
        if self.reader and self.reader.mode != "stationary":
            self.reader.set_position(*tuple(packet["xyz"]))
        self.grid.mark(self.target["id"])
        self.statusBar().showMessage(f"Confirmed {self.target['id']}")
        self._guide()

    def _mark(self):
        self.position = tuple(field.value() for field in self.coords)
        if self.reader and self.reader.mode != "stationary":
            self.reader.set_position(*self.position)
        self.statusBar().showMessage(f"Position set to {self.position} m")

    def _snapshot(self):
        combined = defaultdict(list)
        if self.reader:
            for bssid, rows in self.reader.get_snapshot().items():
                combined[bssid].extend(rows)
        for bssid, rows in self.wireless_measurements.items():
            combined[bssid].extend(rows)
        return combined

    def _save(self):
        snapshot = self._snapshot()
        if not any(snapshot.values()):
            QMessageBox.information(self, "No readings", "There is no data to export yet.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export readings", "wifi_map.csv", "CSV files (*.csv)"
        )
        if path:
            if not path.lower().endswith(".csv"):
                path += ".csv"
            self.statusBar().showMessage(f"Saved {save_csv(snapshot, path)}")

    def _export_figure(self):
        from plot_csv import save_figure

        snapshot = self._snapshot()
        if not any(snapshot.values()):
            csv_path, _ = QFileDialog.getOpenFileName(
                self, "Survey CSV", "wifi_map.csv", "CSV files (*.csv)"
            )
            if not csv_path:
                return
        else:
            csv_path = save_csv(snapshot, "wifi_map_autosave.csv")
        out_path, _ = QFileDialog.getSaveFileName(
            self, "Export survey figure", "wifi_rssi_visualization.png", "PNG images (*.png)"
        )
        if not out_path:
            return
        if not out_path.lower().endswith(".png"):
            out_path += ".png"
        try:
            saved = save_figure(csv_path, out_path)
        except (OSError, ValueError, KeyError) as exc:
            QMessageBox.critical(self, "Could not export figure", str(exc))
            return
        self.statusBar().showMessage(f"Saved figure {saved}")

    def _recover_dump(self):
        from recover_csv import recover_dump

        dump_path, _ = QFileDialog.getOpenFileName(
            self, "Memory or core dump", str(Path.home()), "All files (*)"
        )
        if not dump_path:
            return
        out_path, _ = QFileDialog.getSaveFileName(
            self, "Recovered readings", "wifi_map_recovered.csv", "CSV files (*.csv)"
        )
        if not out_path:
            return
        if not out_path.lower().endswith(".csv"):
            out_path += ".csv"
        try:
            count, kind = recover_dump(dump_path, out_path)
        except OSError as exc:
            QMessageBox.critical(self, "Could not read dump", str(exc))
            return
        if count == 0:
            QMessageBox.information(self, "Nothing recovered", "No Wi-Fi readings were found in that file.")
            return
        self.statusBar().showMessage(f"Recovered {count} {kind} rows to {out_path}")

    def _open_live_map(self):
        self._plot_force = True
        if self.tabs.currentIndex() != 0:
            self.tabs.setCurrentIndex(0)
        else:
            self._update_plot()

    def _on_tab_changed(self, index):
        if index == 1:
            self._ensure_udp(quiet=True)
        if index in (1, 2) and self.survey_state in ("Idle", "Complete"):
            self.survey_method = 0 if index == 1 else 1
        if index == 0:
            self._plot_force = True
            self._update_plot()

    def _scan_active(self):
        return bool(self.host_reader or self.reader) or self.survey_state == "Running"

    def _autosave_checkpoint(self):
        snapshot = self._snapshot()
        if not any(snapshot.values()):
            return
        try:
            path = save_csv(snapshot, "wifi_map_autosave.csv")
        except OSError as exc:
            self.statusBar().showMessage(f"Checkpoint failed: {exc}")
            return
        self.statusBar().showMessage(f"Checkpoint saved {path}")

    def _update_plot(self, *_):
        if not getattr(self, "canvas", None) or not self.canvas.isVisible():
            return
        now = time.monotonic()
        if (
            not self._plot_force
            and self._scan_active()
            and now - self._last_plot_mono < 2.0
        ):
            return
        self._plot_force = False
        self._last_plot_mono = now
        snapshot = self._snapshot()
        active = self.ap_combo.currentData()
        bssids = sorted(snapshot)
        if self.ap_combo.count() != len(bssids) + 1 or any(
            self.ap_combo.itemText(index + 1) != bssid
            for index, bssid in enumerate(bssids)
        ):
            selected = active
            self.ap_combo.blockSignals(True)
            self.ap_combo.clear()
            self.ap_combo.addItem("All access points", "ALL")
            for bssid in bssids:
                self.ap_combo.addItem(bssid, bssid)
            index = self.ap_combo.findData(selected)
            self.ap_combo.setCurrentIndex(max(0, index))
            self.ap_combo.blockSignals(False)
            active = self.ap_combo.currentData()
        if active != "ALL":
            snapshot = {active: snapshot.get(active, [])}

        all_rows = [row for values in snapshot.values() for row in values]
        floors = floor_levels(all_rows)
        selected_floor = self.floor_combo.currentData()
        if self.floor_combo.count() != len(floors) + 1 or any(
            self.floor_combo.itemData(index + 1) != floor
            for index, floor in enumerate(floors)
        ):
            self.floor_combo.blockSignals(True)
            self.floor_combo.clear()
            self.floor_combo.addItem("All floors", None)
            for floor in floors:
                self.floor_combo.addItem(f"Floor at Z = {floor:g} m", floor)
            index = self.floor_combo.findData(selected_floor)
            self.floor_combo.setCurrentIndex(max(index, 0))
            self.floor_combo.blockSignals(False)
            selected_floor = self.floor_combo.currentData()
        if selected_floor is not None:
            snapshot = {
                bssid: rows_on_floor(rows, selected_floor)
                for bssid, rows in snapshot.items()
            }
            snapshot = {bssid: rows for bssid, rows in snapshot.items() if rows}
        self._sync_visual_combo_items()

        self.ax.clear()
        groups, total = [], 0
        for bssid, rows in sorted(snapshot.items()):
            by_device = defaultdict(list)
            for row in rows:
                by_device[row.get("device_id", "USB-ESP")].append(row)
            for device_id, device_rows in sorted(by_device.items()):
                groups.append((device_id, bssid, device_rows))
        ap_colors = plt.get_cmap("tab20")
        if self.plot_mode.currentData() == "aps":
            for index, (bssid, rows) in enumerate(sorted(snapshot.items())):
                if rows:
                    self.ax.scatter(
                        [row["x"] for row in rows], [row["y"] for row in rows],
                        [row["z"] for row in rows], color=ap_colors(index % 20), s=48,
                        label=bssid,
                    )
                    total += len(rows)
        else:
            rows = all_rows
            if rows:
                total = len(rows)
                self._draw_signal_heatmap(rows)
                self.ax.scatter(
                    [row["x"] for row in rows], [row["y"] for row in rows],
                    [row["z"] for row in rows], c=[row["rssi"] for row in rows],
                    cmap="RdYlGn", norm=Normalize(vmin=-90, vmax=-40), s=35,
                    edgecolors="#20242b", linewidths=.55, label="Measured readings",
                )
        if self.grid:
            for visited, color in ((False, "gray"), (True, "green")):
                points = [item["position"] for item in self.grid.waypoints
                          if item["visited"] == visited]
                if points:
                    self.ax.scatter(
                        *zip(*points), facecolors="none" if not visited else color,
                        edgecolors=color, label="visited" if visited else "unvisited",
                    )
        if valid_position(self.position):
            self.ax.scatter(*self.position, c="black", marker="X", s=90, label="current")
        if self.target:
            self.ax.scatter(*self.target["position"], c="red", marker="*", s=130,
                            label="next target")
        self.ax.set(xlabel="X (m)", ylabel="Y (m)", zlabel="Z (m)")
        self.ax.set_title(f"Signal readings · {total}")
        if groups or self.grid:
            self.ax.legend(loc="upper left", fontsize=7)
        self.ax.view_init(elev=27, azim=-55)
        self.plot_summary.setText(f"{total:,} readings · {len(bssids)} access points")
        self.canvas.draw_idle()

    def _draw_signal_heatmap(self, rows):
        """Render an inverse-distance estimate on each sampled Z plane."""
        floors = sorted({round(float(row["z"]), 2) for row in rows})
        norm = Normalize(vmin=-90, vmax=-40)
        for floor in floors:
            layer = [row for row in rows if round(float(row["z"]), 2) == floor]
            if len(layer) < 3:
                continue
            points = np.array([[row["x"], row["y"]] for row in layer], dtype=float)
            values = np.array([row["rssi"] for row in layer], dtype=float)
            if np.unique(points, axis=0).shape[0] < 3:
                continue
            x_grid = np.linspace(points[:, 0].min(), points[:, 0].max(), 24)
            y_grid = np.linspace(points[:, 1].min(), points[:, 1].max(), 24)
            xx, yy = np.meshgrid(x_grid, y_grid)
            queries = np.column_stack((xx.ravel(), yy.ravel()))
            estimate = idw_estimates(points, values, queries)
            zz = np.full_like(xx, floor, dtype=float)
            self.ax.plot_surface(
                xx, yy, zz, facecolors=plt.get_cmap("RdYlGn")(
                    norm(np.asarray(estimate).reshape(xx.shape))
                ),
                alpha=.58, linewidth=0, shade=False,
            )

    def closeEvent(self, event):
        if self.host_reader:
            self.host_reader.stop()
        self._disconnect()
        if self.udp:
            self.udp.stop()
        event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = WiFiMapperApp()
    window.show()
    sys.exit(app.exec())
