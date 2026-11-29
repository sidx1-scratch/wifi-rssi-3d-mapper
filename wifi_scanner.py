#!/usr/bin/env python3
"""Dual-mode Wi-Fi RSSI 3D mapper.

Manual Mode retains the original USB serial workflow. Automatic Survey adds a
versioned UDP link to the optional Android ARCore companion.
"""
import csv, platform, socket, sys, threading, time, tkinter as tk
from collections import defaultdict
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from protocol import decode_packet, event_id, make_packet, encode_packet
from survey import WaypointGrid, guidance, fresh, valid_position

try:
    import serial
    import serial.tools.list_ports
except ImportError:
    sys.exit("pyserial is required. Install it with: pip install pyserial")
try:
    import matplotlib
    matplotlib.use("TkAgg")
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    from matplotlib.colors import Normalize
    from matplotlib.cm import ScalarMappable
except ImportError:
    sys.exit("matplotlib is required. Install it with: pip install matplotlib")


def detect_serial_ports():
    return [p.device for p in sorted(serial.tools.list_ports.comports(), key=lambda p: p.device)]


def guess_best_port():
    ports = serial.tools.list_ports.comports()
    words = ("CP210", "CH340", "CH910", "FTDI", "USB", "usbserial", "Silicon Labs", "wch.cn")
    for p in ports:
        desc = f"{p.description} {p.manufacturer or ''} {p.hwid or ''}"
        if any(word.lower() in desc.lower() for word in words): return p.device
    return ports[0].device if ports else None


class UdpReceiver:
    """Non-blocking receiver for phone position and multi-ESP packets."""
    def __init__(self, ip="0.0.0.0", port=5005):
        self.ip, self.port, self.sock = ip, int(port), None
        self.stop_event, self.thread = threading.Event(), None
        self.lock, self.devices = threading.Lock(), {}
        self.live_position, self.position_address, self.last_position_seq = None, None, -1
        self.on_packet = None

    def start(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind((self.ip, self.port)); self.sock.settimeout(.25)
        self.thread = threading.Thread(target=self._run, daemon=True); self.thread.start()

    def stop(self):
        self.stop_event.set()
        if self.sock: self.sock.close()
        if self.thread: self.thread.join(timeout=1)

    def _run(self):
        while not self.stop_event.is_set():
            try: raw, address = self.sock.recvfrom(8192)
            except (socket.timeout, OSError): continue
            try: packet = decode_packet(raw)
            except (ValueError, UnicodeError): continue
            # ESP uptime timestamps are useful for ordering but are not Unix
            # time; retain the PC receive time for CSV timestamps.
            packet["_received_ms"] = int(time.time() * 1000)
            if packet["type"] == "POSITION_UPDATE":
                xyz = tuple(packet.get("xyz", ()))
                with self.lock:
                    if packet["seq"] > self.last_position_seq and valid_position(xyz):
                        self.last_position_seq = packet["seq"]
                        self.live_position, self.position_address = packet, address
            if packet["type"] in ("SCAN_DATA", "DEVICE_HEARTBEAT"):
                self._device(packet, address)
            if self.on_packet: self.on_packet(packet, address)

    def _device(self, packet, address):
        with self.lock:
            item = self.devices.setdefault(packet["device_id"], {"last_seq": -1, "mode": "mobile"})
            if packet["seq"] <= item["last_seq"]: return
            item.update(last_seq=packet["seq"], last_seen=time.time(), address=address,
                        mode=packet.get("mode", item["mode"]), position=packet.get("position"),
                        scans=item.get("scans", 0) + (packet["type"] == "SCAN_DATA"))


class SerialReader:
    """Legacy SCAN_BEGIN/AP/SCAN_END parser with source metadata."""
    def __init__(self, port, baud=115200, device_id="USB-ESP", mode="mobile", fixed_position=None):
        self.ser, self.device_id, self.mode = serial.Serial(port, baud, timeout=1), device_id, mode
        self.fixed_position = tuple(fixed_position) if valid_position(fixed_position) else None
        self.lock, self.stop_event = threading.Lock(), threading.Event()
        self.measurements, self.current_position = defaultdict(list), None
        self.selected_ap, self.on_scan = None, None
        self.thread = threading.Thread(target=self._run, daemon=True)

    def start(self): self.thread.start()
    def stop(self):
        self.stop_event.set()
        try: self.ser.close()
        except Exception: pass
    def set_position(self, x, y, z):
        with self.lock: self.current_position = (x, y, z)
    def configure(self, device_id, mode, fixed_position=None):
        with self.lock:
            self.device_id, self.mode = device_id, mode
            self.fixed_position = tuple(fixed_position) if valid_position(fixed_position) else None
    def get_snapshot(self):
        with self.lock: return {key: list(value) for key, value in self.measurements.items()}
    def add_scan(self, rows, position, stamp=None, source="serial"):
        if not valid_position(position): return 0
        stamp = time.time() if stamp is None else stamp
        with self.lock:
            for bssid, channel, rssi in rows:
                self.measurements[bssid].append({"bssid": bssid, "x": position[0], "y": position[1], "z": position[2], "channel": channel, "rssi": rssi, "timestamp": stamp, "device_id": self.device_id, "mode": self.mode, "position_source": source})
        return len(rows)
    def _run(self):
        position, rows = None, []
        while not self.stop_event.is_set():
            try:
                raw = self.ser.readline()
                if not raw: continue
                fields = raw.decode("utf-8", errors="ignore").strip().split(",")
                if fields[0] == "SCAN_BEGIN":
                    with self.lock:
                        position = self.fixed_position if self.mode == "stationary" else self.current_position
                    rows = []
                elif fields[0] == "AP" and len(fields) == 4:
                    try: rows.append((fields[1].upper(), int(fields[2]), int(fields[3])))
                    except ValueError: pass
                elif fields[0] == "SCAN_END":
                    count = self.add_scan(rows, position)
                    if count and self.on_scan: self.on_scan(count, position)
                    position, rows = None, []
            except (ValueError, serial.SerialException): self.stop_event.set()


def save_csv(snapshot, path="wifi_map.csv"):
    rows = [row for values in snapshot.values() for row in values]; p = Path(path)
    extended = any(row.get("device_id") not in (None, "USB-ESP") or
                   row.get("mode") == "stationary" or
                   row.get("position_source") not in (None, "serial", "manual")
                   for row in rows)
    fields = ["bssid", "x_m", "y_m", "z_m", "channel", "rssi_dbm", "unix_time"]
    if extended: fields += ["device_id", "device_mode", "position_source"]
    with p.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle); writer.writerow(fields)
        for row in rows:
            values = [row["bssid"], row["x"], row["y"], row["z"], row["channel"], row["rssi"], row["timestamp"]]
            if extended: values += [row.get("device_id", "USB-ESP"), row.get("mode", "mobile"), row.get("position_source", "manual")]
            writer.writerow(values)
    return str(p.resolve())


class WiFiMapperApp:
    MARKERS = ["o", "^", "s", "D", "v", "P", "X", "*", "<", ">"]
    def __init__(self):
        self.root = tk.Tk(); self.root.title("Wi-Fi RSSI 3D Mapper"); self.root.minsize(1050, 720); self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.reader = self.udp = None; self.position = None; self.grid = None; self.target = None
        self.wireless_measurements = defaultdict(list); self.device_configs = {}
        self.survey_state, self.confirmed_events = "Idle", set(); self.mode = tk.StringVar(value="Manual Mode")
        self._build_ui(); self.animation_id = None

    def _build_ui(self):
        top = ttk.Frame(self.root, padding=8); top.pack(fill=tk.X)
        ttk.Label(top, text="Mode:").pack(side=tk.LEFT)
        combo = ttk.Combobox(top, textvariable=self.mode, state="readonly", width=24, values=["Manual Mode", "Mode 1: Automatic Survey"]); combo.pack(side=tk.LEFT, padx=4); combo.bind("<<ComboboxSelected>>", self._mode_changed)
        ttk.Label(top, text="Serial Port:").pack(side=tk.LEFT, padx=(12, 0)); self.port_var = tk.StringVar(); self.port_combo = ttk.Combobox(top, textvariable=self.port_var, width=18, state="readonly"); self.port_combo.pack(side=tk.LEFT, padx=4); ttk.Button(top, text="⟳", width=3, command=self._refresh_ports).pack(side=tk.LEFT)
        ttk.Label(top, text="Baud:").pack(side=tk.LEFT, padx=(10, 0)); self.baud_var = tk.StringVar(value="115200"); ttk.Entry(top, textvariable=self.baud_var, width=8).pack(side=tk.LEFT, padx=4); self.connect_btn = ttk.Button(top, text="Connect", command=self._toggle_connect); self.connect_btn.pack(side=tk.LEFT, padx=8)
        config = ttk.LabelFrame(self.root, text="Scanner configuration", padding=6); config.pack(fill=tk.X, padx=8); self.scanner_vars = {"id": tk.StringVar(value="USB-ESP"), "mode": tk.StringVar(value="mobile"), "x": tk.StringVar(value="0"), "y": tk.StringVar(value="0"), "z": tk.StringVar(value="0")}
        ttk.Label(config, text="Device ID").pack(side=tk.LEFT); ttk.Entry(config, textvariable=self.scanner_vars["id"], width=14).pack(side=tk.LEFT, padx=3); ttk.Label(config, text="Mode").pack(side=tk.LEFT); ttk.Combobox(config, textvariable=self.scanner_vars["mode"], values=["mobile", "stationary"], state="readonly", width=11).pack(side=tk.LEFT, padx=3)
        for label, key in (("Fixed X", "x"), ("Y", "y"), ("Z", "z")):
            ttk.Label(config, text=label).pack(side=tk.LEFT); ttk.Entry(config, textvariable=self.scanner_vars[key], width=6).pack(side=tk.LEFT, padx=2)
        ttk.Button(config, text="Apply scanner config", command=self._apply_scanner_config).pack(side=tk.LEFT, padx=6)
        pos = ttk.LabelFrame(self.root, text="Position (metres)", padding=8); pos.pack(fill=tk.X, padx=8, pady=4); self.coords = []
        for label, attr in (("X:", "x_var"), ("Y:", "y_var"), ("Z:", "z_var")):
            ttk.Label(pos, text=label).pack(side=tk.LEFT); var = tk.StringVar(value="0.0"); setattr(self, attr, var); entry = ttk.Entry(pos, textvariable=var, width=8); entry.pack(side=tk.LEFT, padx=(2, 10)); self.coords.append(entry)
        self.mark_btn = ttk.Button(pos, text="Mark Position", command=self._mark); self.mark_btn.pack(side=tk.LEFT, padx=6); ttk.Button(pos, text="Save CSV", command=self._save).pack(side=tk.LEFT, padx=4); ttk.Label(pos, text="Filter AP:").pack(side=tk.LEFT, padx=(14, 0)); self.ap_var = tk.StringVar(value="ALL"); self.ap_combo = ttk.Combobox(pos, textvariable=self.ap_var, width=20, state="readonly"); self.ap_combo.pack(side=tk.LEFT, padx=4); self.ap_combo.bind("<<ComboboxSelected>>", self._filter)
        survey = ttk.LabelFrame(self.root, text="Automatic Survey", padding=6); survey.pack(fill=tk.X, padx=8); self.grid_vars = {}
        for label, key, default in (("Width", "width", "5"), ("Length", "length", "5"), ("Height", "height", "2.5"), ("Spacing", "spacing", "1"), ("UDP", "port", "5005")):
            ttk.Label(survey, text=label).pack(side=tk.LEFT); self.grid_vars[key] = tk.StringVar(value=default); ttk.Entry(survey, textvariable=self.grid_vars[key], width=7).pack(side=tk.LEFT, padx=(2, 7))
        for text, command in (("Regenerate Grid", self._grid), ("Start", lambda: self._state("Running")), ("Pause", lambda: self._state("Paused")), ("Resume", lambda: self._state("Running")), ("Stop", lambda: self._state("Idle"))): ttk.Button(survey, text=text, command=command).pack(side=tk.LEFT, padx=2)
        self.survey_var = tk.StringVar(value="Idle"); ttk.Label(survey, textvariable=self.survey_var).pack(side=tk.LEFT, padx=8); self.guidance_var = tk.StringVar(value="Manual Mode does not require Android."); ttk.Label(survey, textvariable=self.guidance_var).pack(side=tk.LEFT)
        self.device_var = tk.StringVar(value="ESP scanners: none | Android: disconnected"); ttk.Label(self.root, textvariable=self.device_var, relief="sunken", anchor="w").pack(fill=tk.X, side=tk.BOTTOM, padx=8, pady=(0, 4)); self.status_var = tk.StringVar(value="Disconnected"); ttk.Label(self.root, textvariable=self.status_var, relief="sunken", anchor="w").pack(fill=tk.X, side=tk.BOTTOM, padx=8)
        self.fig = plt.Figure(figsize=(10, 6), dpi=100); self.ax = self.fig.add_subplot(111, projection="3d"); self.norm = Normalize(vmin=-100, vmax=-30); sm = ScalarMappable(norm=self.norm, cmap="turbo"); sm.set_array([]); self.fig.colorbar(sm, ax=self.ax, pad=.12, shrink=.78).set_label("RSSI (dBm) — closer to 0 is stronger"); self.canvas = FigureCanvasTkAgg(self.fig, master=self.root); self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True, padx=8, pady=4); self._refresh_ports(); self._mode_changed()

    def _mode_changed(self, _event=None):
        automatic = self.mode.get().startswith("Mode 1")
        for entry in self.coords: entry.configure(state="readonly" if automatic else "normal")
        self.mark_btn.configure(text="Confirm Waypoint" if automatic else "Mark Position")
        if automatic and self.udp is None:
            try: self.udp = UdpReceiver(port=int(self.grid_vars["port"].get())); self.udp.on_packet = lambda packet, address: self.root.after(0, self._packet, packet, address); self.udp.start(); self.status_var.set(f"UDP listening on {self.udp.port}")
            except (OSError, ValueError) as exc: messagebox.showerror("UDP Error", str(exc)); self.udp = None
        elif not automatic and self.udp: self.udp.stop(); self.udp = None; self.status_var.set("Manual Mode")
    def _refresh_ports(self):
        ports = detect_serial_ports(); self.port_combo["values"] = ports or ["(none)"]; best = guess_best_port(); self.port_var.set(best if best in ports else (ports[0] if ports else "(none)"))
    def _toggle_connect(self): self._disconnect() if self.reader else self._connect()
    def _connect(self):
        try:
            fixed = self._fixed_position()
            self.reader = SerialReader(self.port_var.get(), int(self.baud_var.get()), self.scanner_vars["id"].get().strip() or "USB-ESP", self.scanner_vars["mode"].get(), fixed)
        except (ValueError, serial.SerialException) as exc: return messagebox.showerror("Serial Error", str(exc))
        self.reader.on_scan = lambda count, position: self.root.after(0, lambda: self.status_var.set(f"Scan: {count} APs at {position}")); self.reader.start(); self.connect_btn.configure(text="Disconnect"); self._update_plot()
    def _disconnect(self):
        if self.reader: self.reader.stop(); self.reader = None
        self.connect_btn.configure(text="Connect")
        if self.animation_id: self.root.after_cancel(self.animation_id); self.animation_id = None
    def _fixed_position(self):
        try: return tuple(float(self.scanner_vars[key].get()) for key in ("x", "y", "z"))
        except ValueError: raise ValueError("Fixed scanner X, Y, Z must be numbers")
    def _apply_scanner_config(self):
        try: fixed = self._fixed_position()
        except ValueError as exc: return messagebox.showerror("Scanner Error", str(exc))
        device_id = self.scanner_vars["id"].get().strip() or "ESP"; mode = self.scanner_vars["mode"].get()
        self.device_configs[device_id] = {"mode": mode, "position": fixed}
        if self.reader: self.reader.configure(device_id, mode, fixed)
        self.status_var.set(f"Configured {device_id} as {mode}" + (f" at {fixed}" if mode == "stationary" else ""))
    def _packet(self, packet, address):
        if packet["type"] == "POSITION_UPDATE" and valid_position(packet.get("xyz")):
            self.position = tuple(packet["xyz"]); [var.set(f"{value:.3f}") for var, value in zip((self.x_var, self.y_var, self.z_var), self.position)]
        elif packet["type"] == "WAYPOINT_MARK": self._confirm(packet)
        elif packet["type"] == "SCAN_DATA": self._wireless_scan(packet)
        if self.udp:
            with self.udp.lock: devices = dict(self.udp.devices)
            labels = [f"{key}: {'Connected' if time.time()-value.get('last_seen', 0)<5 else 'Disconnected'}" for key, value in devices.items()]
            self.device_var.set("ESP scanners: " + (", ".join(labels) or "none") + f" | Android: {address[0]}:{address[1]}")
        self._guide()
        if self.animation_id is None: self._update_plot()

    def _wireless_scan(self, packet):
        """Store a wireless scan only at a valid mobile position or fixed station.

        A mobile ESP scan is paired with the latest phone position only when
        its timestamp is no older than the 500 ms association window. A
        stationary packet must carry its configured fixed position.
        """
        if not isinstance(packet.get("aps"), list): return
        device_id = packet["device_id"]; configured = self.device_configs.get(device_id, {})
        mode = configured.get("mode", packet.get("mode", "mobile"))
        position = configured.get("position") if mode == "stationary" else None
        if position is None and mode == "stationary": position = tuple(packet.get("position", ()))
        source = "stationary-fixed" if mode == "stationary" else "android-live"
        if position is None:
            with self.udp.lock:
                live = dict(self.udp.live_position) if self.udp.live_position else None
            if not live or not fresh(live): return
            position = tuple(live["xyz"])
        rows = []
        for ap in packet["aps"]:
            try: rows.append((str(ap["bssid"]).upper(), int(ap["channel"]), int(ap["rssi"])))
            except (KeyError, TypeError, ValueError): continue
        if not valid_position(position): return
        stamp = packet.get("_received_ms", int(time.time() * 1000)) / 1000.0
        for bssid, channel, rssi in rows:
            self.wireless_measurements[bssid].append({"bssid": bssid, "x": position[0], "y": position[1], "z": position[2], "channel": channel, "rssi": rssi, "timestamp": stamp, "device_id": device_id, "mode": mode, "position_source": source})
    def _grid(self):
        try: self.grid = WaypointGrid(*(self.grid_vars[key].get() for key in ("width", "length", "height", "spacing"))); self.confirmed_events.clear(); self._guide(); self.status_var.set(f"Generated {len(self.grid.waypoints)} waypoints")
        except ValueError as exc: messagebox.showerror("Grid Error", str(exc))
    def _state(self, state):
        if state == "Running" and self.grid is None: self._grid()
        self.survey_var.set(state); self.survey_state = state; self._guide()
    def _guide(self):
        if not self.grid: return
        self.target = self.grid.next_target(self.position)
        if not self.target: self.survey_var.set("Complete"); self.guidance_var.set("Survey complete"); return
        info = guidance(self.position, self.target["position"]); self.guidance_var.set(f"Target {self.target['id']} {self.target['position']} | {info['distance_m']} m | {info['direction']} {info['suggested_distance_m']} m | {self.grid.visited_count}/{len(self.grid.waypoints)}")
        self._send_guidance(info)

    def _send_guidance(self, info):
        if not self.udp or not self.udp.position_address or not self.target: return
        packet = make_packet("NEXT_WAYPOINT", "computer", int(time.time() * 1000),
                             waypoint_id=self.target["id"], target_xyz=self.target["position"],
                             guidance=info, progress=self.grid.visited_count,
                             remaining=self.grid.remaining_count, status=self.survey_state)
        try: self.udp.sock.sendto(encode_packet(packet), self.udp.position_address)
        except OSError: pass
    def _confirm(self, packet):
        if self.survey_state != "Running" or not self.target or packet.get("waypoint_id") != self.target["id"] or not fresh(packet): return
        if packet.get("event_id") in self.confirmed_events: return
        self.confirmed_events.add(packet.get("event_id"));
        if self.reader and self.reader.mode != "stationary": self.reader.set_position(*tuple(packet["xyz"]))
        self.grid.mark(self.target["id"]); self.status_var.set(f"Confirmed {self.target['id']}"); self._guide()
    def _mark(self):
        if self.mode.get().startswith("Mode 1"): return self.status_var.set("Use Mark / Confirm on Android; live positions never confirm waypoints")
        if not self.reader: return messagebox.showinfo("Info", "Connect to a serial port first.")
        try: position = tuple(float(var.get()) for var in (self.x_var, self.y_var, self.z_var))
        except ValueError: return messagebox.showerror("Error", "X, Y, Z must be numbers.")
        if self.reader.mode != "stationary": self.reader.set_position(*position)
        self.status_var.set(f"Position set to {position} m")
    def _save(self):
        if not self.reader and not self.wireless_measurements: return messagebox.showinfo("Info", "No data to save.")
        path = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("CSV", "*.csv")], initialfile="wifi_map.csv")
        if path:
            combined = defaultdict(list)
            if self.reader:
                for bssid, rows in self.reader.get_snapshot().items(): combined[bssid].extend(rows)
            for bssid, rows in self.wireless_measurements.items(): combined[bssid].extend(rows)
            self.status_var.set(f"Saved → {save_csv(combined, path)}")
    def _filter(self, _event=None):
        if self.reader: self.reader.selected_ap = None if self.ap_var.get() == "ALL" else self.ap_var.get()
    def _update_plot(self):
        if not self.reader and not self.wireless_measurements: return
        snapshot = defaultdict(list)
        if self.reader:
            for bssid, rows in self.reader.get_snapshot().items(): snapshot[bssid].extend(rows)
            active = self.reader.selected_ap
        else: active = None
        for bssid, rows in self.wireless_measurements.items(): snapshot[bssid].extend(rows)
        self.ap_combo["values"] = ["ALL"] + sorted(snapshot); snapshot = {active: snapshot.get(active, [])} if active else snapshot; self.ax.clear(); total = 0
        groups = []
        for bssid, rows in sorted(snapshot.items()):
            by_device = defaultdict(list)
            for row in rows: by_device[row.get("device_id", "USB-ESP")].append(row)
            for device_id, device_rows in sorted(by_device.items()): groups.append((device_id, bssid, device_rows))
        for index, (device_id, bssid, rows) in enumerate(groups):
            if rows: self.ax.scatter([r["x"] for r in rows], [r["y"] for r in rows], [r["z"] for r in rows], c=[r["rssi"] for r in rows], cmap="turbo", norm=self.norm, s=55, marker=self.MARKERS[index % len(self.MARKERS)], label=f"{device_id}:{bssid}"); total += len(rows)
        if self.grid:
            for visited, color, marker in ((False, "gray", "o"), (True, "green", "o")):
                points = [item["position"] for item in self.grid.waypoints if item["visited"] == visited]
                if points: self.ax.scatter(*zip(*points), facecolors="none" if not visited else color, edgecolors=color, marker=marker, label="visited" if visited else "unvisited")
        if valid_position(self.position): self.ax.scatter(*self.position, c="black", marker="X", s=100, label="current")
        if self.target: self.ax.scatter(*self.target["position"], c="red", marker="*", s=150, label="next target")
        self.ax.set(xlabel="X (m)", ylabel="Y (m)", zlabel="Z (m)"); self.ax.set_title(f"Wi-Fi RSSI 3D Map — {total} readings"); self.ax.legend(loc="upper left", fontsize=7); self.ax.view_init(elev=27, azim=-55); self.canvas.draw_idle(); self.animation_id = self.root.after(1000, self._update_plot)
    def _on_close(self):
        self._disconnect()
        if self.udp: self.udp.stop()
        self.root.destroy()
    def run(self): self.root.mainloop()


if __name__ == "__main__": WiFiMapperApp().run()
