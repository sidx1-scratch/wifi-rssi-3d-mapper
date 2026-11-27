#!/usr/bin/env python3
"""
Wi-Fi RSSI 3D Mapper — Live serial scanner with Tkinter GUI.

Reads Wi-Fi scan data from an ESP8266 or ESP32 over serial,
plots RSSI in real-time 3D, and saves results to CSV.

Works on Linux, macOS, and Windows.
"""

import csv
import platform
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from collections import defaultdict
from pathlib import Path

try:
    import serial
    import serial.tools.list_ports
except ImportError:
    sys.exit(
        "pyserial is required.  Install it with:\n"
        "  pip install pyserial"
    )

try:
    import matplotlib
    matplotlib.use("TkAgg")
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    from matplotlib.colors import Normalize
    from matplotlib.cm import ScalarMappable
except ImportError:
    sys.exit(
        "matplotlib is required.  Install it with:\n"
        "  pip install matplotlib"
    )


# ── Auto-detect serial port ─────────────────────────────────────────

def detect_serial_ports():
    """Return a list of serial port device paths, best guesses first."""
    ports = serial.tools.list_ports.comports()
    candidates = []
    for p in sorted(ports, key=lambda p: p.device):
        candidates.append(p.device)
    return candidates


def guess_best_port():
    """Pick the most likely ESP port for the current OS."""
    ports = serial.tools.list_ports.comports()
    # Prioritise known ESP USB-serial chips
    chip_keywords = ["CP210", "CH340", "CH910", "FTDI", "USB", "usbserial",
                     "Silicon Labs", "wch.cn", "Prolific"]
    for p in ports:
        desc = f"{p.description} {p.manufacturer or ''} {p.hwid or ''}"
        if any(kw.lower() in desc.lower() for kw in chip_keywords):
            return p.device
    # Fallback: platform-specific defaults
    system = platform.system()
    for p in ports:
        if system == "Linux" and ("ttyUSB" in p.device or "ttyACM" in p.device):
            return p.device
        if system == "Darwin" and ("usbserial" in p.device or "usbmodem" in p.device):
            return p.device
        if system == "Windows" and "COM" in p.device:
            return p.device
    return ports[0].device if ports else None


# ── Serial reader thread ────────────────────────────────────────────

class SerialReader:
    """Reads ESP scan frames from a serial port in a background thread."""

    def __init__(self, port, baud=115200):
        self.ser = serial.Serial(port, baud, timeout=1)
        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.measurements = defaultdict(list)   # bssid -> [(x,y,z,ch,rssi,t)]
        self.current_position = None
        self.selected_ap = None
        self._thread = threading.Thread(target=self._run, daemon=True)
        self.on_scan = None  # callback(count, position)

    def start(self):
        self._thread.start()

    def stop(self):
        self.stop_event.set()
        try:
            self.ser.close()
        except Exception:
            pass

    def set_position(self, x, y, z):
        with self.lock:
            self.current_position = (x, y, z)

    def get_snapshot(self):
        with self.lock:
            return {b: list(r) for b, r in self.measurements.items()}

    def _run(self):
        scan_pos = None
        scan_rows = []
        while not self.stop_event.is_set():
            try:
                raw = self.ser.readline()
                if not raw:
                    continue
                line = raw.decode("utf-8", errors="ignore").strip()
                fields = line.split(",")

                if fields[0] == "SCAN_BEGIN":
                    with self.lock:
                        scan_pos = self.current_position
                    scan_rows = []

                elif fields[0] == "AP" and len(fields) == 4:
                    try:
                        bssid = fields[1].upper()
                        channel = int(fields[2])
                        rssi = int(fields[3])
                    except ValueError:
                        continue
                    scan_rows.append((bssid, channel, rssi))

                elif fields[0] == "SCAN_END":
                    if scan_pos is not None and scan_rows:
                        stamp = time.time()
                        with self.lock:
                            for bssid, channel, rssi in scan_rows:
                                self.measurements[bssid].append(
                                    (*scan_pos, channel, rssi, stamp)
                                )
                        if self.on_scan:
                            self.on_scan(len(scan_rows), scan_pos)
                    scan_pos = None
                    scan_rows = []

            except (ValueError, serial.SerialException):
                if not self.stop_event.is_set():
                    self.stop_event.set()
                break


# ── CSV I/O ──────────────────────────────────────────────────────────

def save_csv(snapshot, path="wifi_map.csv"):
    p = Path(path)
    with p.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["bssid", "x_m", "y_m", "z_m",
                     "channel", "rssi_dbm", "unix_time"])
        for bssid, rows in snapshot.items():
            for x, y, z, ch, rssi, t in rows:
                w.writerow([bssid, x, y, z, ch, rssi, t])
    return str(p.resolve())


# ── Tkinter GUI ──────────────────────────────────────────────────────

class WiFiMapperApp:
    """Full GUI: port selection, position controls, live 3D plot, save."""

    MARKERS = ["o", "^", "s", "D", "v", "P", "X", "*", "<", ">"]

    def __init__(self):
        self.reader = None
        self.root = tk.Tk()
        self.root.title("Wi-Fi RSSI 3D Mapper")
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.minsize(900, 650)
        self._build_ui()
        self._animation_id = None

    # ── UI construction ──────────────────────────────────────────

    def _build_ui(self):
        top = ttk.Frame(self.root, padding=8)
        top.pack(fill=tk.X)

        # Port selector
        ttk.Label(top, text="Serial Port:").pack(side=tk.LEFT)
        self.port_var = tk.StringVar()
        self.port_combo = ttk.Combobox(
            top, textvariable=self.port_var, width=22, state="readonly"
        )
        self.port_combo.pack(side=tk.LEFT, padx=(4, 0))
        ttk.Button(top, text="⟳", width=3,
                   command=self._refresh_ports).pack(side=tk.LEFT, padx=2)

        # Baud
        ttk.Label(top, text="Baud:").pack(side=tk.LEFT, padx=(12, 0))
        self.baud_var = tk.StringVar(value="115200")
        ttk.Entry(top, textvariable=self.baud_var, width=8).pack(
            side=tk.LEFT, padx=(4, 0)
        )

        # Connect / Disconnect
        self.connect_btn = ttk.Button(
            top, text="Connect", command=self._toggle_connect
        )
        self.connect_btn.pack(side=tk.LEFT, padx=(16, 0))

        # ── Position frame ───────────────────────────────────────
        pos = ttk.LabelFrame(self.root, text="Position (metres)", padding=8)
        pos.pack(fill=tk.X, padx=8)

        for label, attr in [("X:", "x_var"), ("Y:", "y_var"), ("Z:", "z_var")]:
            ttk.Label(pos, text=label).pack(side=tk.LEFT)
            var = tk.StringVar(value="0.0")
            setattr(self, attr, var)
            ttk.Entry(pos, textvariable=var, width=7).pack(
                side=tk.LEFT, padx=(2, 10)
            )

        ttk.Button(pos, text="Mark Position",
                   command=self._mark_position).pack(side=tk.LEFT, padx=8)
        ttk.Button(pos, text="Save CSV",
                   command=self._save_csv).pack(side=tk.LEFT, padx=4)

        # AP filter
        ttk.Label(pos, text="Filter AP:").pack(side=tk.LEFT, padx=(16, 0))
        self.ap_var = tk.StringVar(value="ALL")
        self.ap_combo = ttk.Combobox(
            pos, textvariable=self.ap_var, width=20, state="readonly"
        )
        self.ap_combo.pack(side=tk.LEFT, padx=4)
        self.ap_combo.bind("<<ComboboxSelected>>", self._on_ap_filter)

        # ── Status bar ───────────────────────────────────────────
        self.status_var = tk.StringVar(value="Disconnected")
        ttk.Label(self.root, textvariable=self.status_var,
                  relief="sunken", anchor="w").pack(
            fill=tk.X, side=tk.BOTTOM, padx=8, pady=(0, 4)
        )

        # ── Matplotlib canvas ────────────────────────────────────
        self.fig = plt.Figure(figsize=(9, 6), dpi=100)
        self.ax = self.fig.add_subplot(111, projection="3d")
        self.rssi_norm = Normalize(vmin=-100, vmax=-30)
        self.rssi_sm = ScalarMappable(norm=self.rssi_norm, cmap="turbo")
        self.rssi_sm.set_array([])
        self.cbar = self.fig.colorbar(
            self.rssi_sm, ax=self.ax, pad=0.12, shrink=0.78
        )
        self.cbar.set_label("RSSI (dBm) — closer to 0 is stronger")

        canvas = FigureCanvasTkAgg(self.fig, master=self.root)
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True, padx=8, pady=4)
        self.canvas = canvas

        # Populate ports
        self._refresh_ports()

    # ── Port helpers ─────────────────────────────────────────────

    def _refresh_ports(self):
        ports = detect_serial_ports()
        self.port_combo["values"] = ports if ports else ["(none)"]
        best = guess_best_port()
        if best and best in ports:
            self.port_var.set(best)
        elif ports:
            self.port_var.set(ports[0])

    # ── Connect / disconnect ─────────────────────────────────────

    def _toggle_connect(self):
        if self.reader is None:
            self._connect()
        else:
            self._disconnect()

    def _connect(self):
        port = self.port_var.get()
        if not port or port == "(none)":
            messagebox.showerror("Error", "No serial port selected.")
            return
        try:
            baud = int(self.baud_var.get())
        except ValueError:
            messagebox.showerror("Error", "Invalid baud rate.")
            return
        try:
            self.reader = SerialReader(port, baud)
        except serial.SerialException as e:
            messagebox.showerror("Serial Error", str(e))
            self.reader = None
            return
        self.reader.on_scan = self._on_scan_callback
        self.reader.start()
        self.connect_btn.config(text="Disconnect")
        self.status_var.set(f"Connected to {port} @ {baud}")
        self._start_plot_refresh()

    def _disconnect(self):
        if self.reader:
            self.reader.stop()
            self.reader = None
        if self._animation_id:
            self.root.after_cancel(self._animation_id)
            self._animation_id = None
        self.connect_btn.config(text="Connect")
        self.status_var.set("Disconnected")

    # ── Callbacks ────────────────────────────────────────────────

    def _on_scan_callback(self, count, position):
        """Called from serial thread; schedule UI update."""
        self.root.after(0, lambda: self.status_var.set(
            f"Scan: {count} APs at {position}"
        ))

    def _mark_position(self):
        if self.reader is None:
            messagebox.showinfo("Info", "Connect to a serial port first.")
            return
        try:
            x = float(self.x_var.get())
            y = float(self.y_var.get())
            z = float(self.z_var.get())
        except ValueError:
            messagebox.showerror("Error", "X, Y, Z must be numbers.")
            return
        self.reader.set_position(x, y, z)
        self.status_var.set(f"Position set to ({x}, {y}, {z}) m")

    def _save_csv(self):
        if self.reader is None:
            messagebox.showinfo("Info", "No data to save.")
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV", "*.csv")],
            initialfile="wifi_map.csv",
        )
        if path:
            snap = self.reader.get_snapshot()
            saved = save_csv(snap, path)
            self.status_var.set(f"Saved → {saved}")

    def _on_ap_filter(self, _event=None):
        if self.reader:
            val = self.ap_var.get()
            with self.reader.lock:
                self.reader.selected_ap = None if val == "ALL" else val

    # ── Plot refresh loop ────────────────────────────────────────

    def _start_plot_refresh(self):
        self._update_plot()

    def _update_plot(self):
        if self.reader is None:
            return
        snapshot = self.reader.get_snapshot()
        with self.reader.lock:
            active_ap = self.reader.selected_ap

        # Update AP filter combo
        all_bssids = sorted(snapshot.keys())
        current_vals = list(self.ap_combo["values"])
        new_vals = ["ALL"] + all_bssids
        if new_vals != current_vals:
            self.ap_combo["values"] = new_vals

        if active_ap:
            snapshot = {b: r for b, r in snapshot.items() if b == active_ap}

        self.ax.clear()
        total = 0
        for idx, (bssid, rows) in enumerate(sorted(snapshot.items())):
            if not rows:
                continue
            xs = [r[0] for r in rows]
            ys = [r[1] for r in rows]
            zs = [r[2] for r in rows]
            rssis = [r[4] for r in rows]
            self.ax.scatter(
                xs, ys, zs, c=rssis, cmap="turbo",
                norm=self.rssi_norm, s=55,
                marker=self.MARKERS[idx % len(self.MARKERS)],
                alpha=0.9, label=bssid,
            )
            total += len(rows)

        self.ax.set_xlabel("X (m)")
        self.ax.set_ylabel("Y (m)")
        self.ax.set_zlabel("Z (m)")
        title = f"Wi-Fi RSSI 3D Map — {total} readings"
        if active_ap:
            title += f" — {active_ap}"
        self.ax.set_title(title)
        if len(snapshot) > 1:
            self.ax.legend(loc="upper left", fontsize=7)
        self.ax.view_init(elev=27, azim=-55)
        self.canvas.draw_idle()

        self._animation_id = self.root.after(1000, self._update_plot)

    # ── Main loop ────────────────────────────────────────────────

    def _on_close(self):
        self._disconnect()
        self.root.destroy()

    def run(self):
        self.root.mainloop()


# ── Entry point ──────────────────────────────────────────────────────

def main():
    app = WiFiMapperApp()
    app.run()


if __name__ == "__main__":
    main()
