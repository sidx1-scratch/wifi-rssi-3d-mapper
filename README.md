<div align="center">

# 📡 Wi-Fi RSSI 3D Mapper

**Map Wi-Fi signal strength in 3D space using an ESP8266 or ESP32**

[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.8+-green.svg)](https://python.org)
[![Platform](https://img.shields.io/badge/Platform-Linux%20%7C%20macOS%20%7C%20Windows-lightgrey.svg)](#-getting-started)

<img src="wifi_rssi_visualization.png" alt="RSSI Visualization" width="800"/>

*Scan Wi-Fi access points, record signal strength at different locations, and visualise the data in real-time 3D — all from a simple Tkinter GUI.*

</div>

---

## ✨ Features

- 🔌 **Auto-detect serial port** — no need to know `/dev/ttyUSB0` or `COM3`
- 🖥️ **Tkinter GUI** — connect, set position, filter APs, and save CSV with clicks
- 📊 **Live 3D RSSI plot** — colour-coded scatter updated every second
- 💾 **CSV export** — standard format for further analysis
- 📈 **Static visualisation** — generate a 4-panel PNG from any CSV
- 🔧 **ESP8266 + ESP32 firmware** included and ready to flash
- 🐧🍎🪟 **Cross-platform** — Linux, macOS, and Windows

---

## 📁 Project Structure

```
wifi-rssi-3d-mapper/
├── wifi_scanner.py                  # Main app — Tkinter GUI + live 3D plot
├── plot_csv.py                      # Generate a PNG from a CSV file
├── requirements.txt                 # Python dependencies
├── wifi_map.csv                     # Sample data
├── wifi_rssi_visualization.png      # Sample visualisation output
├── firmware/
│   ├── esp8266_scanner/
│   │   └── esp8266_scanner.ino      # Arduino sketch for ESP8266
│   └── esp32_scanner/
│       └── esp32_scanner.ino        # Arduino sketch for ESP32
├── LICENSE                          # Apache 2.0
└── README.md
```

---

## 🚀 Getting Started

### Prerequisites

- **Python 3.8+** (any OS)
- **An ESP8266 or ESP32 board** flashed with the included firmware
- A USB cable to connect the board to your computer

### 1. Install Python dependencies

```bash
pip install -r requirements.txt
```

### 2. Flash the firmware

See [Flashing the ESP Firmware](#-flashing-the-esp-firmware) below.

### 3. Run the app

```bash
python wifi_scanner.py
```

That's it. The GUI opens, auto-detects your serial port, and you're ready to scan.

---

## 🖥️ Using the GUI

| Control | What it does |
|---|---|
| **Serial Port** dropdown | Pick the detected port (auto-selected) |
| **⟳** button | Refresh the port list |
| **Baud** | Default 115200 — matches the firmware |
| **Connect / Disconnect** | Open or close the serial connection |
| **X, Y, Z** fields | Your current position in metres |
| **Mark Position** | Tell the app where the sensor is right now |
| **Filter AP** dropdown | Show all APs or just one BSSID |
| **Save CSV** | Export all readings to a `.csv` file |

> **Tip:** Set a room corner as your origin (0, 0, 0). Move the sensor, update X/Y/Z, click **Mark Position**, then wait for a scan or two. Repeat at every location you want to map.

---

## 📈 Generate a Static Visualisation

Already have a `wifi_map.csv`? Create a 4-panel figure:

```bash
python plot_csv.py                              # uses wifi_map.csv → wifi_rssi_visualization.png
python plot_csv.py --csv mydata.csv --out out.png
```

The output includes:
1. **3D RSSI scatter** — full spatial view
2. **Top-down heat-map** — mean signal per (X, Y)
3. **Histogram** — RSSI distribution per AP
4. **Time series** — signal stability over time

---

## 🔧 Flashing the ESP Firmware

Both sketches use the **Arduino IDE** (or **PlatformIO**).

### Option A — Arduino IDE

1. **Install the Arduino IDE** from [arduino.cc](https://www.arduino.cc/en/software)

2. **Add the board package:**

   | Board | Board Manager URL |
   |---|---|
   | ESP8266 | `https://arduino.esp8266.com/stable/package_esp8266com_index.json` |
   | ESP32 | `https://espressif.github.io/arduino-esp32/package_esp32_index.json` |

   Go to **File → Preferences → Additional Board Manager URLs**, paste the URL, then open **Tools → Board → Boards Manager** and install the package.

3. **Select your board:**

   | Board | Arduino IDE setting |
   |---|---|
   | NodeMCU 1.0 (ESP-12E) | **Tools → Board → ESP8266 Boards → NodeMCU 1.0 (ESP-12E Module)** |
   | ESP32 Dev Module | **Tools → Board → ESP32 Arduino → ESP32 Dev Module** |

4. **Open the sketch:**
   - ESP8266: `firmware/esp8266_scanner/esp8266_scanner.ino`
   - ESP32: `firmware/esp32_scanner/esp32_scanner.ino`

5. **Select the port:**
   - **Tools → Port** → pick the port that appeared when you plugged in the board

6. **Upload:** Click the **→ Upload** button

7. **Verify:** Open **Tools → Serial Monitor** at **115200 baud**. You should see:
   ```
   READY,ESP8266_WIFI_SCANNER
   SCAN_BEGIN,1234,5
   AP,AA:BB:CC:DD:EE:FF,6,-65
   ...
   SCAN_END
   ```

### Option B — PlatformIO (CLI)

```bash
# ESP8266
cd firmware/esp8266_scanner
pio init --board nodemcuv2
pio run --target upload

# ESP32
cd firmware/esp32_scanner
pio init --board esp32dev
pio run --target upload
```

### Troubleshooting

| Problem | Fix |
|---|---|
| Port not showing up | Install the USB-serial driver: **CP2102** → [silabs.com](https://www.silabs.com/developers/usb-to-uart-bridge-vcp-drivers), **CH340** → [wch-ic.com](http://www.wch-ic.com/downloads/CH341SER_ZIP.html) |
| Upload fails on Linux | Add yourself to the `dialout` group: `sudo usermod -aG dialout $USER` then log out/in |
| Upload fails on macOS | Allow the driver in **System Preferences → Security & Privacy** |
| "Access denied" on Windows | Close any other Serial Monitor / PuTTY using the same COM port |

---

## 🐧🍎🪟 Platform Notes

| OS | Serial port names | Notes |
|---|---|---|
| **Linux** | `/dev/ttyUSB0`, `/dev/ttyACM0` | May need `dialout` group |
| **macOS** | `/dev/cu.usbserial-*`, `/dev/cu.usbmodem*` | Driver may need approval |
| **Windows** | `COM3`, `COM4`, … | Install CP2102/CH340 driver |

The app auto-detects ports on all three platforms. No `--port` flag needed.

---

## 📊 Sample Data

The included [`wifi_map.csv`](wifi_map.csv) contains ~2900 readings from 12 access points scanned at multiple (X, Y, Z) positions. Use it to test `plot_csv.py` or to explore the data format.

---

## 🤝 Contributing

Pull requests welcome! If you have an idea or found a bug, open an issue.

---

## 📄 License

This project is licensed under the **Apache License 2.0** — see the [LICENSE](LICENSE) file for details.
