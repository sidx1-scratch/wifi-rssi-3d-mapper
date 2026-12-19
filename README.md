<div align="center">

# 📡 Wi-Fi RSSI 3D Mapper

**Map Wi-Fi signal strength in 3D space using an ESP8266 or ESP32**

[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.8+-green.svg)](https://python.org)
[![Platform](https://img.shields.io/badge/Platform-Linux%20%7C%20macOS%20%7C%20Windows-lightgrey.svg)](#-getting-started)

<img src="wifi_rssi_visualization.png" alt="RSSI Visualization" width="800"/>

*Scan Wi-Fi access points, record signal strength at different locations, and visualise the data in real-time 3D — with your computer's Wi-Fi adapter or an ESP scanner.*

</div>

---

## Important Changes

This release adds an optional Automatic Survey mode while preserving the
original USB/manual mapper:

- A Manual Mode / Mode 1 selector and a background, versioned UDP receiver.
- ARCore companion project in `android_tracker/` with separate live-position
  and explicit waypoint-confirmation packet types.
- Computer-generated 3D waypoint grids, movement guidance, progress markers,
  stale-position rejection (500 ms), and duplicate/out-of-order protection.
- Device identity and stationary/mobile source metadata for multi-ESP designs.
- Optional ESP Wi-Fi scan packets; USB serial remains the default.

The computer is authoritative for waypoint selection. A live phone position
updates the current marker and guidance only; it never completes a waypoint.
Only a matching, fresh `WAYPOINT_MARK` packet can advance the survey.

## Backward Compatibility

Existing users do not need to change their setup just to continue using the
original mapper. Manual Mode keeps editable X/Y/Z fields, Mark Position,
115200-baud USB serial, the existing `SCAN_BEGIN`, `AP,BSSID,CHANNEL,RSSI`, and
`SCAN_END` parser behavior, and the legacy seven-column CSV header. Existing
CSV files remain readable by `plot_csv.py`. Android, wireless ESP operation,
and multiple scanners are optional; no phone or network configuration is
needed for the original workflow.

The firmware's wireless settings are disabled by default and contain only
placeholders. Do not commit Wi-Fi passwords or private network details.

## ESP Operating Modes

In **mobile** mode, an ESP travels with the user and the computer associates
its timestamped scans with the phone's nearby confirmed position. In
**stationary** mode, configure a fixed XYZ position for that device; its
readings are recorded at that position and are never paired with the phone's
moving coordinates. If the ESP stays stationary, the measurements describe
signal strength at the ESP's location, not at the phone's changing location.
The phone's ARCore coordinates alone cannot tell you where a stationary ESP
is. Mixed deployments preserve each device ID, mode, position, timestamp,
position source, BSSID, channel, and RSSI so hardware differences can be
calibrated instead of silently averaged.

Wireless ESP packets are JSON version 1 and identify the device, sequence,
timestamp, mode, and AP list. Give every scanner a unique `DEVICE_ID`; all
devices may send to the same PC. The desktop tracks last-seen time and keeps device identities separate in the
data model. Wireless ESP access-point readings are plotted and exported along
with serial and computer-adapter measurements.

## Android Companion

Open `android_tracker/` in Android Studio, install SDK 35 and the ARCore
dependency, and install on an ARCore-capable phone. Enter the computer's LAN IP
and UDP port 5005, grant camera permission, and press Connect. The APK in the
v1.1.0 release is a debug build still undergoing testing; do not treat it as a
production release. The app sends
`POSITION_UPDATE` continuously when connected and sends `WAYPOINT_MARK` only
when Mark / Confirm Position is pressed. Reset Origin sets the local origin;
ARCore visual-inertial tracking can drift and may become limited or paused.

The Android project contains the native Kotlin UDP/protocol boundary, ARCore
session lifecycle, camera preview, tracking-state checks, origin reset, and
coordinate conversion. Android Studio or the documented command-line Gradle
toolchain can build it; no WebView is used. The debug APK remains under testing
and has not been validated on physical ARCore hardware in this environment.

## Configuration and Migration

Manual users can run `python wifi_scanner.py` exactly as before. For Automatic
Survey, select Mode 1, leave the default UDP port at 5005, enter room
dimensions and spacing, generate the grid, then Start. The phone and PC must
be on the same LAN. Existing configuration files are not rewritten. Firmware
wireless mode is opt-in by changing the clearly marked constants in the sketch;
USB output remains the default.

### Configure ESP Wi-Fi mode

USB serial is enabled by default. To use wireless scan packets, open the
matching sketch under `firmware/` and edit only the configuration constants near
the top of the file:

```cpp
static const bool ENABLE_WIFI = true;
static const bool SINGLE_CHANNEL_SCAN = false;
static const uint8_t SCAN_CHANNEL = 1;
static const char WIFI_SSID[] = "your-network-name";
static const char WIFI_PASSWORD[] = "your-network-password";
static const char DEVICE_ID[] = "ESP32-01";       // unique per scanner
static const char DESTINATION_PC[] = "192.168.1.50"; // computer LAN IP
static const uint16_t DESTINATION_PORT = 5005;
```

Use the equivalent ESP8266 sketch constants when configuring an ESP8266. Set a
different `DEVICE_ID` for every scanner. `DESTINATION_PC` must be the computer
running `wifi_scanner.py`, and UDP port `5005` must be allowed through the
computer firewall. Flash the sketch while the board is connected by USB, then
power the board from a USB battery bank or other stable 5 V source. Wireless
mode does not require the USB cable to remain connected after flashing.

The configured Wi-Fi network must be reachable by the ESP and the computer;
guest networks with client isolation may prevent packets from arriving. The
ESP sends scan data to the computer; it does not require direct communication
with the Android phone. Do not commit real SSIDs or passwords to the
repository. For faster experimental scans, set `SINGLE_CHANNEL_SCAN` to
`true` and choose `SCAN_CHANNEL`, but scan speed depends on the board and
driver. The default full-scan behavior remains the compatibility path.

## Change Log

### Unreleased automatic-survey upgrade

Added `protocol.py`, `survey.py`, UDP position/device handling, mode switching,
grid and guidance calculations, Android Studio sources, and optional firmware
wireless configuration. Modified `wifi_scanner.py`, both firmware sketches,
and this README. Preserved the original serial parser, baud rate, manual
coordinates, Mark Position workflow, and legacy CSV columns. New metadata is
appended only when non-USB device identity is present.

Known limitations: firmware compilation requires the matching Arduino board
cores; this environment has not flashed physical hardware. The Android project
has not been validated on a physical ARCore device here. Wireless stationary
devices must be configured with a fixed position before their packets are
accepted. Important waypoint acknowledgements and full phone-side survey-state
recovery remain future hardening work.

## Community Testing

Some features are not yet fully tested. If anyone wants to test the untested
features, they are free to do so and document any problems they encounter.


## ✨ Features

- 🔌 **Auto-detect serial port** — no need to know `/dev/ttyUSB0` or `COM3`
- 🖥️ **Desktop GUI** — a streamlined Qt interface for computer Wi-Fi or ESP scanners
- 📶 **Computer Wi-Fi scanning** — collect nearby AP readings without an ESP board
- 📊 **Live 3D RSSI plot** — colour-coded scatter updated every second
- 💾 **CSV export** — standard format for further analysis
- 📈 **Static visualisation** — generate a 4-panel PNG from any CSV
- 🔧 **ESP8266 + ESP32 firmware** included and ready to flash
- 🐧🍎🪟 **Cross-platform** — Linux, macOS, and Windows

---

## 📁 Project Structure

```
wifi-rssi-3d-mapper/
├── wifi_scanner.py                  # Main app — Qt GUI + live 3D plot
├── host_wifi.py                     # Native OS Wi-Fi scan adapters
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
- **Optional:** an ESP8266 or ESP32 board flashed with the included firmware
- **Optional:** a USB data cable to connect an ESP to your computer

### 1. Clone the repo, create a virtual environment, and install dependencies

```bash
git clone https://github.com/sidx1-scratch/wifi-rssi-3d-mapper.git
cd wifi-rssi-3d-mapper

# Create a virtual environment
python3 -m venv .venv        # Windows: python -m venv .venv
```

Activate the virtual environment for your OS:

| OS / Shell | Command |
|---|---|
| **Linux / macOS** (`bash`/`zsh`) | `source .venv/bin/activate` |
| **Windows** (PowerShell) | `.venv\Scripts\Activate.ps1` |
| **Windows** (Command Prompt) | `.venv\Scripts\activate.bat` |

Then install the Python packages:

```bash
pip install -r requirements.txt
```

### 2. (Optional) Flash the ESP firmware

See [Flashing the ESP Firmware](#-flashing-the-esp-firmware) below if you want
to use an ESP scanner.

### 3. (Optional) Connect your ESP

For USB scanning, connect the flashed board using a data-capable USB cable.
Computer Wi-Fi scanning does not require an ESP or serial connection.

### 4. Run the app

```bash
python wifi_scanner.py
```

That's it. The GUI opens with **Computer Wi-Fi adapter** selected; no ESP is
required to start collecting readings. Choose **ESP8266 / ESP32 (USB)** to use
the serial scanner instead.

---

## 🖥️ Using the GUI

| Control | What it does |
|---|---|
| **Collection source** | Select the computer's own Wi-Fi adapter or an ESP over USB |
| **Start computer scan** | Scan nearby access points every five seconds without an ESP |
| **Serial port / baud** | Select and connect an ESP8266 or ESP32 over USB |
| **X, Y, Z** | Set the measurement position in metres |
| **Mark position** | Update the current position for an ESP scanner |
| **Filter / Export CSV** | Filter the map by BSSID or save all readings |

Computer scanning uses the OS-provided Wi-Fi tools: NetworkManager (`nmcli`) on
Linux, `netsh` on Windows, and the `airport` scan utility on macOS. Some tools
report signal as a percentage rather than dBm; those readings are converted to
an approximate dBm value and are not directly comparable to ESP RSSI values.
Wi-Fi scans can be restricted by the operating system while the adapter is
disconnected, in use as a hotspot, or subject to platform permissions.

> **Tip:** Set a room corner as your origin (0, 0, 0). Move the sensor or computer, update X/Y/Z, click **Mark Position**, then wait for a scan or two. Repeat at every location you want to map.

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

Choose whichever tool you prefer below. All methods work for both **ESP8266 (NodeMCU 1.0 ESP-12E)** and **ESP32**.

> **Note:** Make sure you use a **USB data cable** (not a charge-only cable) and plug the board into your computer before flashing.

---

### Option A — Arduino IDE (GUI, easiest for beginners)

1. **Install the Arduino IDE** from [arduino.cc](https://www.arduino.cc/en/software).
2. **Add the board package URLs** in **File → Preferences → Additional Boards Manager URLs** (separate multiple URLs with a comma or put each on a new line):
   - **ESP8266:** `https://arduino.esp8266.com/stable/package_esp8266com_index.json`
   - **ESP32:** `https://espressif.github.io/arduino-esp32/package_esp32_index.json`
3. **Install the board core** via **Tools → Board → Boards Manager**:
   - Search `esp8266` and install **esp8266 by ESP8266 Community**
   - Search `esp32` and install **esp32 by Espressif Systems**
4. **Open the sketch** for your board:
   - ESP8266: `firmware/esp8266_scanner/esp8266_scanner.ino`
   - ESP32: `firmware/esp32_scanner/esp32_scanner.ino`
5. **Select your board and port:**

   | Board | Tools → Board | Recommended Upload Speed |
   |---|---|---|
   | **NodeMCU 1.0 (ESP-12E)** | **ESP8266 Boards → NodeMCU 1.0 (ESP-12E Module)** | `115200` |
   | **ESP32 Dev Module** | **ESP32 Arduino → ESP32 Dev Module** | `921600` (or `115200` if unstable) |

   Then go to **Tools → Port** and select the port for your board.
6. **Upload:** Click **→ Upload**. (On some ESP32 boards, hold the **BOOT** button while `Connecting...` appears, then release.)

---

### Option B — Arduino CLI (Terminal)

1. Install [`arduino-cli`](https://arduino.github.io/arduino-cli/latest/installation/).
2. Run the commands for your board (replace `<PORT>` with your serial port, e.g. `/dev/ttyUSB0`, `/dev/cu.usbserial-0001`, or `COM3`):

```bash
# ── ESP8266 (NodeMCU 1.0 ESP-12E) ─────────────────────────────
arduino-cli config init
arduino-cli config add board_manager.additional_urls https://arduino.esp8266.com/stable/package_esp8266com_index.json
arduino-cli core update-index
arduino-cli core install esp8266:esp8266

arduino-cli compile --fqbn esp8266:esp8266:nodemcuv2 firmware/esp8266_scanner
arduino-cli upload -p <PORT> --fqbn esp8266:esp8266:nodemcuv2 firmware/esp8266_scanner
```

```bash
# ── ESP32 (ESP32 Dev Module) ──────────────────────────────────
arduino-cli config init
arduino-cli config add board_manager.additional_urls https://espressif.github.io/arduino-esp32/package_esp32_index.json
arduino-cli core update-index
arduino-cli core install esp32:esp32

arduino-cli compile --fqbn esp32:esp32:esp32 firmware/esp32_scanner
arduino-cli upload -p <PORT> --fqbn esp32:esp32:esp32 firmware/esp32_scanner
```

---

### Option C — PlatformIO (VS Code Extension or CLI)

PlatformIO expects source files in a `src/` folder (or a `src_dir` setting in `platformio.ini`).

#### Using PlatformIO CLI

```bash
# ── ESP8266 (NodeMCU 1.0 ESP-12E) ─────────────────────────────
mkdir -p /tmp/pio_esp8266/src
cp firmware/esp8266_scanner/esp8266_scanner.ino /tmp/pio_esp8266/src/main.cpp
cd /tmp/pio_esp8266
pio project init --board nodemcuv2
pio run --target upload
```

```bash
# ── ESP32 (ESP32 Dev Module) ──────────────────────────────────
mkdir -p /tmp/pio_esp32/src
cp firmware/esp32_scanner/esp32_scanner.ino /tmp/pio_esp32/src/main.cpp
cd /tmp/pio_esp32
pio project init --board esp32dev
pio run --target upload
```

> **Windows (PowerShell):** Use `mkdir`, `copy`, and `$env:TEMP` instead of `/tmp`.

#### Using PlatformIO in VS Code
1. Install the **PlatformIO IDE** extension in VS Code.
2. Create a **New Project** and choose **NodeMCU 1.0 (ESP-12E Module)** (`nodemcuv2`) or **Espressif ESP32 Dev Module** (`esp32dev`) with the **Arduino** framework.
3. Replace `src/main.cpp` with the contents of `firmware/esp8266_scanner/esp8266_scanner.ino` (for ESP8266) or `firmware/esp32_scanner/esp32_scanner.ino` (for ESP32) and add `#include <Arduino.h>` at the top of `src/main.cpp`.
4. Click **PlatformIO: Upload** (`→`) in the bottom status bar.

---

### Option D — `esptool.py` (Flashing compiled `.bin` files directly)

If you exported a compiled `.bin` (e.g., via **Sketch → Export Compiled Binary** in Arduino IDE or `arduino-cli compile -e`):

```bash
pip install esptool
```

```bash
# ── ESP8266 (NodeMCU 1.0 ESP-12E) ─────────────────────────────
esptool.py --chip esp8266 --port <PORT> --baud 115200 write_flash 0x00000 firmware.bin

# ── ESP32 (full merged binary or bootloader + partitions + app)
esptool.py --chip esp32 --port <PORT> --baud 460800 write_flash -z 0x10000 firmware.bin
```

---

### Option E — Browser / Web Flasher (No IDE needed for `.bin`)

If you have a compiled `.bin` (or merged binary from Arduino IDE / PlatformIO), you can flash straight from Chrome or Edge using **[Adafruit ESPTool](https://adafruit.github.io/Adafruit_WebSerial_ESPTool/)** or **[ESP Tool Web](https://espressif.github.io/esptool-js/)**:
1. Open the web flasher in Chrome or Microsoft Edge (WebSerial required).
2. Click **Connect** and pick your board's serial port.
3. Select your `.bin` file (`0x0` for ESP8266, `0x10000` for ESP32 app binary or `0x0` for a merged binary) and click **Program**.

### Official ESP Tool Web buttons

These buttons open Espressif's hosted [ESP Tool Web](https://espressif.github.io/esptool-js/):

- [Open ESP Tool Web for ESP8266](https://espressif.github.io/esptool-js/) · [Download ESP8266 binary](https://github.com/sidx1-scratch/wifi-rssi-3d-mapper/releases/download/v1.1.0/esp8266_scanner.bin)
- [Open ESP Tool Web for ESP32](https://espressif.github.io/esptool-js/) · [Download ESP32 merged binary](https://github.com/sidx1-scratch/wifi-rssi-3d-mapper/releases/download/v1.1.0/esp32_scanner-merged.bin)

The official hosted tool does not accept a firmware-file URL, so GitHub cannot
automatically inject a Release asset into its file picker. Download the matching
binary first, open the tool, choose the file, and use flash address `0x00000`
for both listed binaries. Chrome or Edge and a user-approved USB serial port are
required. The repository's optional [preloading project flasher](https://sidx1-scratch.github.io/wifi-rssi-3d-mapper/web_flasher/)
serves the release assets through the same GitHub Pages origin, so its preload
path works in Firefox as well as Chromium browsers before you approve the port.

---

### Verify the Firmware Worked

Open any serial monitor (Arduino IDE Serial Monitor, `pio device monitor -b 115200`, or `screen <PORT> 115200`) at **115200 baud**. You should see:
```
READY,ESP8266_WIFI_SCANNER
SCAN_BEGIN,1234,5
AP,AA:BB:CC:DD:EE:FF,6,-65
...
SCAN_END
```
*(On ESP32 the first line will say `READY,ESP32_WIFI_SCANNER`.)*

Once verified, **close the Serial Monitor** (so it doesn't lock the port), keep the board plugged into your computer, and launch `python wifi_scanner.py`.

### Troubleshooting

| Problem | Fix |
|---|---|
| Port not showing up | Try a different USB cable (many are charge-only). Install the USB-serial driver: **CP2102** → [silabs.com](https://www.silabs.com/developers/usb-to-uart-bridge-vcp-drivers), **CH340** → [wch-ic.com](http://www.wch-ic.com/downloads/CH341SER_ZIP.html) |
| Upload hangs on `Connecting...` | Hold the **BOOT** (or **FLASH**) button on the board until flashing starts, then release |
| Upload fails on Linux | Add yourself to the `dialout` group: `sudo usermod -aG dialout $USER` then log out and back in |
| Upload fails on macOS | Allow the USB-serial driver in **System Settings → Privacy & Security** |
| "Access denied" on Windows | Close Arduino Serial Monitor, PuTTY, or any other program using the COM port |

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
