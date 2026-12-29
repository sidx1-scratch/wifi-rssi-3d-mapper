<div align="center">

# Wi-Fi RSSI 3D Mapper

**Walk a room, record signal strength, and see it in 3D.**

[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.8+-green.svg)](https://python.org)
[![Platform](https://img.shields.io/badge/Platform-Linux%20%7C%20macOS%20%7C%20Windows-lightgrey.svg)](#start-here)

<img src="wifi_rssi_visualization.png" alt="RSSI Visualization" width="800"/> 

<img width="2683" height="2063" alt="wifi_map_recovered" src="https://github.com/user-attachments/assets/041308ca-11fe-42b6-8fa6-7de52aaa9e80" />
(1. an actual scan, 2. a fully recovered image using the tool)

### Use the computer you already have, or add an ESP8266, ESP32, or an Android phone later. Nothing below the first section is required to collect a map.

</div>

---

## Pick a starting point

| You want to… | Go to |
|---|---|
| See a map in a few minutes, no board and no phone | [Start here](#start-here) |
| Walk a grid and not lose the survey if the app closes | [Survey a room](#survey-a-room) |
| Understand the buttons, files, and CSV | [The desktop app](#the-desktop-app) |
| Flash a board or use the phone | [Hardware and Android](#hardware-and-android) |
| Change scan speed, packet format, or recovery | [Reference](#reference) |

---

## Start here

You need Python 3.8 or newer. An ESP board is optional.

```bash
git clone https://github.com/sidx1-scratch/wifi-rssi-3d-mapper.git
cd wifi-rssi-3d-mapper
python3 -m venv .venv
```

Activate the virtual environment:

| OS / shell | Command |
|---|---|
| Linux / macOS | `source .venv/bin/activate` |
| Windows PowerShell | `.venv\Scripts\Activate.ps1` |
| Windows Command Prompt | `.venv\Scripts\activate.bat` |

```bash
pip install -r requirements.txt
python wifi_scanner.py
```

The window opens on **Computer Wi-Fi adapter**. Press **Start computer scan**. Pick a corner of the room as `(0, 0, 0)`, type the metres you walked into **X / Y / Z**, and press **Mark position** before each new spot.

On Linux this uses NetworkManager (`nmcli`), and falls back to plain `iw` when NetworkManager is not installed (`iw` scans need administrator rights). On Windows it uses `netsh`. On macOS it uses the `airport` utility. With more than one Wi-Fi adapter the app asks each one in turn and keeps the first that hears something. Those tools sometimes report a percentage instead of dBm; the app converts that to an approximate dBm value, so computer readings are not identical to ESP readings. The status bar describes every sweep — how many access points, from how many networks, on which adapter — or why the list came back empty. A scan can also fail while the adapter is off, shared as a hotspot, or blocked by an OS permission.

---

## Survey a room

Open the **No Android survey** tab if you are carrying the computer or an ESP yourself. Open **Android survey** when a phone is sending positions. That tab collects from the same **Collection source** as the Live map, so the computer Wi-Fi adapter works there too; the ESP settings are hidden while that source is selected.

1. Enter the room width, length, height, and spacing, then generate the grid.
2. Choose **Mobile — follow generated waypoints**.
3. Set **Scans at each waypoint**. The default is 3. The survey stays on that coordinate until that many full sweeps finish, then moves to the next point.
4. Press **Start**. Follow the on-screen coordinate. Each finished waypoint is written to `wifi_map_autosave.csv` in the working directory, so a sleep, a driver stall, or a closed window does not wipe the walk.
5. Press **Export CSV** when you want a copy under another name. Press **Export survey figure** for the six-panel PNG.

**Open Live map** switches to the 3D view. The map redraws only while that tab is visible, and at most about twice a second during a scan, so the window stays responsive on a long walk. Coverage is a translucent inverse-distance surface; measured samples stay as outlined markers.

The same waypoint counter is used with an ESP or a phone. The computer does not mark a phone waypoint complete from live position alone. Only a fresh, matching **Mark position** on the phone advances an Android survey.

### Connecting the phone

The **Android survey** tab has its own **Phone connection** box. It listens on the UDP port as soon as the tab is open, and it shows the two values the phone needs: `This computer: 192.168.1.50` in the window header, and `192.168.1.50 · port 5005` under **Enter in the phone app**. It answers a phone's `PHONE_HELLO` and position packets with `LINK_ACK`, which is what the phone means by `Connected to …`. **Start listening** and **Stop listening** control it by hand, changing the **UDP port** field rebinds it, and **Status** says whether a phone has been heard from. The header reads `No LAN address — join a Wi-Fi network` while the computer is not on one.

The current waypoint id is the large blue number under the survey buttons on both survey tabs, with the survey state and the distance guidance beneath it.

With the computer adapter as the source, each computer sweep is stored at the phone's live position, so the laptop and the phone count as one moving scanner. A sweep that arrives when the phone has no position younger than two seconds is held rather than stored at the wrong place.

---

## The desktop app

| Control | What it does |
|---|---|
| **Collection source** | Computer Wi-Fi adapter, or an ESP over USB. The Android survey tab uses this source too and hides the ESP settings while the computer adapter is selected |
| **Phone connection** | The address and port for the Android app, whether the computer is listening, and when the phone was last heard from |
| **Start computer scan** | Repeated sweeps from the laptop radio |
| **Pause after each computer scan** | Extra wait after a sweep. Default `0.25` s. Raise it when you want each repeat to be a new radio sample |
| **Serial port / baud** | USB ESP. Baud stays `115200`. **Refresh ports** rescans |
| **X, Y, Z / Mark position** | Where the next USB reading is stored, in metres |
| **Filter / Floor / Visualization** | One access point, one floor, or the heatmap versus per-AP markers. The same controls exist on the survey tabs |
| **Export CSV** | All readings collected this session, plus the access-point summary and the heat-map grid |
| **Export survey figure** | Six-panel PNG of the current session, or of a CSV you pick when the session is empty |
| **Recover readings from dump** | Salvage rows from a core dump or memory image |

### How fast a “scan” is

One scan is one full radio sweep, not three quick samples inside a single sweep.

- **Computer.** `nmcli` is called with `--rescan auto`. NetworkManager returns the current list immediately and starts a new sweep only when its cache is stale (often 10–20 seconds). The pause box is the only extra delay the app adds. Three scans at one coordinate can finish in about a second, and those three can be copies of the same sweep until NetworkManager scans again. Increase the pause if you need independent samples.
- **ESP.** After you reflash, the gap between sweeps is 200 ms and Wi-Fi sleep is off. On the ESP32 each channel is listened to for 120 ms, so a 2.4 GHz pass is on the order of 1.5 seconds. The ESP8266 still uses the core’s full-channel scan; the old extra 7 second wait is gone.

### Pictures from a CSV

```bash
python wifi_scanner.py plot
python wifi_scanner.py plot --csv mydata.csv --out out.png
```

The PNG has a 3D scatter, the signal-strength heat-map, a histogram per access point, signal versus time, a mean-RSSI bar chart per access point, and the access-point positions on a top-down map. The same function runs from **Export survey figure**.

### Recovering data after a crash

Use the saved CSV before attempting memory recovery. The app writes
`wifi_map_autosave.csv` in its **working directory** after each completed
waypoint in a mobile grid survey. It is a normal CSV and does not need the
`recover` command:

1. Find the directory from which you launched `python wifi_scanner.py`.
2. Copy `wifi_map_autosave.csv` somewhere safe before restarting the app. A
   later survey can replace that file.
3. Open the copy in the app with **Export survey figure**, or render it from a
   terminal:

   ```bash
   python wifi_scanner.py plot --csv wifi_map_autosave.csv --out recovered.png
   ```

4. To continue using the readings as a new survey file, copy or rename the CSV;
   the app does not automatically reload the previous session or resume its
   waypoint progress.

The autosave is a waypoint checkpoint, not a write-after-every-reading journal.
It is updated when a mobile grid waypoint finishes. A crash can therefore lose
readings since the last completed waypoint. For a manual walk, a stationary
survey, or extra protection between checkpoints, press **Export CSV** regularly
and save copies outside the working directory. The regular export contains the
session readings and derived sections; the autosave is overwritten at the next
checkpoint.

#### Get a dump or log from the crashed run

`recover` does not make a dump and cannot restore the app's whole session. It
searches bytes from a file you already have. A dump can contain fragments of
Python objects and scan buffers still resident in memory, but data may already
have been discarded or overwritten. A normal Python exception, forced quit,
power loss, or operating-system kill often produces **no core dump**. Set up
crash capture before reproducing a crash if you need a memory image.

**Linux (core dump).** Start the app from a terminal with core dumps enabled:

```bash
ulimit -c unlimited
python wifi_scanner.py
```

After a process crash, check where this machine stores cores:

```bash
cat /proc/sys/kernel/core_pattern
```

If it names a file such as `core` or `core.%p`, look in the process's working
directory (or the configured directory) and copy the resulting core file. If
the pattern starts with a pipe, the system is handing cores to a collector;
on systemd systems, find and export the crashed process's entry:

```bash
coredumpctl list
coredumpctl info <PID>
coredumpctl dump <PID> --output=wifi_scanner.core
```

Replace `<PID>` with the Python process ID shown for the relevant crash. Some
systems disable core collection or impose size limits; `ulimit` cannot override
those system policies. A text traceback captured from the terminal is useful
for diagnosing the crash, but is not a memory dump.

**Windows (Windows Error Reporting local dump).** For future crashes, enable a
full local dump for the Python executable. In an elevated PowerShell window,
create a dump folder and configure Windows Error Reporting:

```powershell
New-Item -ItemType Directory -Force C:\CrashDumps
$key = 'HKLM:\SOFTWARE\Microsoft\Windows\Windows Error Reporting\LocalDumps\python.exe'
New-Item -Path $key -Force
New-ItemProperty -Path $key -Name DumpFolder -PropertyType ExpandString -Value 'C:\CrashDumps' -Force
New-ItemProperty -Path $key -Name DumpType -PropertyType DWord -Value 2 -Force
```

The folder must be writable by the Windows account running the app. If you
launch the GUI with `pythonw.exe` rather than `python.exe`, configure a
`pythonw.exe` subkey instead. After a crash, copy the newly created `.dmp`
file from `C:\CrashDumps`. This setting applies to future crashes; it cannot
recreate a dump for an earlier one.

**macOS and other crash reports.** Look for a report for Python in
`~/Library/Logs/DiagnosticReports/` (or the system's configured crash-report
location). A `.crash` or `.ips` report is usually diagnostic text, not a raw
process memory image. You can try any report or log with `recover`, but expect
only whatever BSSIDs or supported row text it actually contains. Do not mistake
a traceback or crash report for a complete recovery source.

#### Run recovery

Install the project dependencies first if this is a fresh checkout, then point
the command at a **copy** of the dump or log. The output path is a new CSV:

```bash
python wifi_scanner.py recover /path/to/wifi_scanner.core --out wifi_map_recovered.csv
```

Windows example:

```powershell
python wifi_scanner.py recover C:\CrashDumps\python.exe.1234.dmp --out .\wifi_map_recovered.csv
```

You can also open the GUI, choose **Recover readings from dump**, select the
artifact, and choose where to save the recovered CSV. The command prints the
number and type of rows found. If `--out` is omitted, the output is
`wifi_map_recovered.csv` in the current directory. The recovered CSV has these
columns: `bssid,x_m,y_m,z_m,channel,rssi_dbm,unix_time`.

Recovery scans the file for these byte patterns, in priority order:

1. Full reading fragments containing
   `bssid,x,y,z,channel,rssi,timestamp`. These retain the position and time
   when all seven values survived together.
2. ESP serial lines like `AP,AA:BB:CC:DD:EE:FF,6,-65`. These retain BSSID,
   channel, and RSSI, but have no position or timestamp.
3. Distinct BSSIDs such as `AA:BB:CC:DD:EE:FF`. These produce one row per
   address with the measurement fields blank.

The command uses the first pattern type that yields any matches; it does not
combine partial ESP rows with full rows. Memory can contain duplicate readings,
stale data, or coincidental text that resembles a reading, so inspect the
output before treating it as authoritative. A BSSID-only result identifies
networks but does **not** recover signal strengths or locations. If zero rows
are found, the artifact may not contain recognizable scan data; a crash report
or a dump taken after memory was cleared is not enough. The tool does not
connect to Wi-Fi, read the computer's autosave, repair the app, or reconstruct
survey progress. Preserve the original artifact and write recovery output to a
different file so you do not overwrite your only copy.

### Files

```
wifi-rssi-3d-mapper/
├── wifi_scanner.py          # Everything Python: GUI, scanners, tools (see below)
├── .github/workflows/       # Web flasher deploy, release-asset builds
├── requirements.txt
├── wifi_map.csv             # Sample readings
├── firmware/esp8266_scanner/
├── firmware/esp32_scanner/
├── android_tracker/         # Optional ARCore phone app
├── tests/                   # Unit tests for the Python side
└── web_flasher/             # Optional browser flasher
```

`wifi_scanner.py` holds the whole Python side so there are no local imports to chase: the GUI, the UDP vocabulary shared with the phone, the computer Wi-Fi scanners (`nmcli` / `netsh` / `airport` / `iw`), the survey maths (grids, guidance, IDW), and both command-line tools (`plot`, `recover`). It is a single file by design; the Android app, the firmware, and the web flasher are separate projects.

A normal export has seven columns: `bssid`, `x_m`, `y_m`, `z_m`, `channel`, `rssi_dbm`, `unix_time`. Device id, mode, and position source are added only when the reading did not come from a plain USB ESP, and an `ssid` column is added when the scanner reported the network name. Older CSVs still load.

The same file then carries two more blocks, each preceded by a blank line and a `# section` marker:

| Block | Contents |
|---|---|
| `# access_points` | One row per access point: `ssid`, channel, reading and position counts, device count, floors, mean/min/max RSSI, first and last seen, and the centroid |
| `# heatmap` | The inverse-distance grid behind the live heat-map: `floor_z`, `x_m`, `y_m`, `est_rssi_dbm` |

The `plot` command reads all three blocks and falls back to recomputing them when an older CSV only has readings.

The included [`wifi_map.csv`](wifi_map.csv) has about 2900 readings from 12 access points. It is enough to try `python wifi_scanner.py plot --csv wifi_map.csv` before you collect your own.

---

## Hardware and Android

Skip this section if the computer adapter is enough.

### USB ESP

Flash `firmware/esp8266_scanner` or `firmware/esp32_scanner`, plug in a **data** cable, choose **ESP8266 / ESP32 (USB)** in the app, pick the port, and press **Connect ESP**. The serial text is unchanged:

```
READY,ESP8266_WIFI_SCANNER
SCAN_BEGIN,1234,5
AP,AA:BB:CC:DD:EE:FF,6,-65
SCAN_END
```

ESP32 prints `READY,ESP32_WIFI_SCANNER`. Close any serial monitor before the app connects, or the port stays busy. Reflash boards that still wait 7 seconds between sweeps; the faster timing is in the sketches, not in the Python app alone.

| Board | Arduino board entry | Upload speed |
|---|---|---|
| NodeMCU 1.0 (ESP-12E) | ESP8266 → NodeMCU 1.0 (ESP-12E Module) | 115200 |
| ESP32 Dev Module | ESP32 → ESP32 Dev Module | 921600, or 115200 if that fails |

Board package URLs:

- ESP8266: `https://arduino.esp8266.com/stable/package_esp8266com_index.json`
- ESP32: `https://espressif.github.io/arduino-esp32/package_esp32_index.json`

Prebuilt binaries from the rolling latest release can be flashed in the browser. Download the file first, then open [ESP Tool Web](https://espressif.github.io/esptool-js/) and use address `0x00000`:

- [ESP8266 binary](https://github.com/sidx1-scratch/wifi-rssi-3d-mapper/releases/download/latest/esp8266_scanner.bin)
- [ESP32 merged binary](https://github.com/sidx1-scratch/wifi-rssi-3d-mapper/releases/download/latest/esp32_scanner-merged.bin)

The optional [project flasher](https://sidx1-scratch.github.io/wifi-rssi-3d-mapper/web_flasher/) serves the same latest release assets.

### Built assets on every push

Every push to `main` runs the **Build release assets** workflow (`.github/workflows/build-assets.yml`). It compiles `esp8266_scanner.bin` (ESP8266 core 3.1.2, NodeMCU 1.0), `esp32_scanner-merged.bin` (ESP32 core 3.3.12, ESP32 Dev Module), and `wifi-rssi-3d-mapper-android-debug.apk` (JDK 17, Gradle 8.7, SDK 35), stores all three as downloadable artifacts on the run, and replaces them on the rolling `latest` release, whose notes name the commit they came from. Your existing release tags are left alone. Run the workflow by hand from the Actions tab and fill in a release tag to put the same three files on that release instead.

Terminal equivalents, with `<PORT>` such as `/dev/ttyUSB0`, `/dev/cu.usbserial-0001`, or `COM3`:

```bash
arduino-cli compile --fqbn esp8266:esp8266:nodemcuv2 firmware/esp8266_scanner
arduino-cli upload -p <PORT> --fqbn esp8266:esp8266:nodemcuv2 firmware/esp8266_scanner

arduino-cli compile --fqbn esp32:esp32:esp32 firmware/esp32_scanner
arduino-cli upload -p <PORT> --fqbn esp32:esp32:esp32 firmware/esp32_scanner
```

| Problem | What to try |
|---|---|
| No port listed | Use a data cable. Install the CP2102 or CH340 USB-serial driver |
| `Connecting...` never ends | Hold **BOOT** until the write starts, then release |
| Linux permission denied | `sudo usermod -aG dialout $USER`, then log out and back in |
| Port busy | Close the Arduino serial monitor, PuTTY, or `screen` |

Ports look like `/dev/ttyUSB0` or `/dev/ttyACM0` on Linux, `/dev/cu.usbserial-*` on macOS, and `COM3` on Windows. The app lists them; you do not pass a `--port` flag.

### ESP over Wi-Fi

USB is the default. Wireless send is off until you edit the constants at the top of the sketch and flash again:

```cpp
static const bool ENABLE_WIFI = true;
static const bool SINGLE_CHANNEL_SCAN = false;
static const uint8_t SCAN_CHANNEL = 1;
static const char WIFI_SSID[] = "your-network-name";
static const char WIFI_PASSWORD[] = "your-network-password";
static const char DEVICE_ID[] = "ESP32-01";          // unique per board
static const char DESTINATION_PC[] = "192.168.1.50"; // this computer
static const uint16_t DESTINATION_PORT = 5005;
```

Do not commit real network names or passwords. Each board needs its own `DEVICE_ID`. The computer and the board must be on a LAN that allows client-to-client traffic. The ESP talks to the computer, not to the phone. After flashing, USB can be disconnected if the board has its own 5 V supply.

`SINGLE_CHANNEL_SCAN` limits the sweep to `SCAN_CHANNEL`. That is faster and hears only that channel. Leave it false for a whole-band map.

Packets are JSON version 1: device id, sequence, timestamp, mode, and the access-point list. The app keeps each device separate and shows whether it was seen in the last 5 seconds.

**Mobile** means the board moves with you and readings attach to the current survey coordinate. **Stationary** means you type a fixed XYZ for that device id; those readings stay at that point and are not paired with the phone. A stationary board describes the signal at the board, not at the phone.

### Android phone

`android_tracker/` is an optional ARCore app (SDK 35). It is a debug build and has not been treated as a finished store release. The screen is a guided flow: the card under the camera view always states the next step — allow the camera, find your position, connect, walk, mark — and the buttons that cannot do anything useful yet are disabled with the reason printed underneath. Raw coordinates, the ARCore state and packet counts sit behind **Show technical details**.

1. Open the project in Android Studio and install it on an ARCore phone. The APK does not bundle the AR engine itself: the first launch asks Google Play to install **Google Play Services for AR**, and asks again on any later launch where it is missing, so nobody has to hunt for it.
2. On the computer, open the **Android survey** tab. It starts listening on UDP port **5005** by itself and prints the address to type in: `This computer: 192.168.1.50` in the header and `192.168.1.50 · port 5005` in **Phone connection**. Pick the **Collection source**; the computer adapter needs no ESP settings, so that box is hidden.
3. Generate the grid and press **Start**. Starting the survey also starts the computer scan when the computer adapter is the source.
4. On the phone, allow the camera — the ARCore install prompt follows it on a first run — then enter the address and port shown on the computer and press **Connect**. The phone sends `PHONE_HELLO` until the computer answers with `LINK_ACK`, so the link line changes to `Connected to …` as soon as the computer hears it — a running survey is not needed for that. Both values are remembered for next time, and the address fields hide themselves once connected (**Change** brings them back).
5. **Set (0,0,0) here** when you are standing at your `(0, 0, 0)`.
6. Walk to the waypoint shown as the large id on the computer, which the phone shows in its waypoint card and in a chip on the camera view, and press **Mark position**. A toast confirms the id and coordinate that were recorded. Live tracking updates the marker and the guidance text only.

ARCore can drift, pause, or report limited tracking, and the phone names the reason it is struggling — too dark, too much movement, not enough texture — on its status chip and in the card below it. Positions older than 500 ms are ignored, and a repeated event id is ignored. The phone never completes a waypoint by merely moving.

---

## Reference

### What the computer decides

Waypoint order is chosen on the computer. A live phone position cannot skip ahead. Completion is a `WAYPOINT_MARK` whose id matches the current target, whose timestamp is fresh, and whose event id has not been used. USB **Mark position** only sets where the next ESP reading is stored; it does not step an automatic grid.

### Firmware timing

| Setting | Value | Effect |
|---|---|---|
| `SCAN_INTERVAL_MS` | 200 | Minimum gap after a sweep starts. The sweep itself is longer, so the next pass usually begins as soon as the last one returns |
| ESP32 dwell | 120 ms per channel | Active scan, enough for a typical 100 ms beacon. Quieter or non-beaconing devices are easier to miss than with a 300 ms dwell |
| ESP8266 dwell | core default | The sketch cannot set per-channel time; it only removes the old 7 s pause and disables modem sleep |
| Computer pause | 0.25 s default | App-side wait after `nmcli` / `netsh` / `airport` returns |

The sketches do not join a network unless `ENABLE_WIFI` is true, and they do not capture client traffic. ESP8266 is 2.4 GHz only. Some ESP32 modules also hear 5 GHz; that depends on the silicon, not on this sketch.

### Compatibility

Manual X/Y/Z, **Mark position**, 115200 baud, and the `SCAN_BEGIN` / `AP,BSSID,CHANNEL,RSSI` / `SCAN_END` lines behave as before. Android, wireless ESP, and extra scanners are optional. There is no separate config file to migrate.

### Limits

Firmware still has to be compiled with the matching ESP8266 or ESP32 core; flashing has to be done on your own hardware. The Android project has not been validated here on a physical ARCore phone. A wireless stationary board is ignored until that device id has a fixed position. Rebuilding a full in-progress phone survey after the computer restarts is not implemented; use `wifi_map_autosave.csv` for the readings themselves.

---

## Contributing

Pull requests and issue reports are welcome, including notes from hardware this repo has not been run on.

The Python side has unit tests covering the CSV export and figure, the survey maths, and each computer scanner's output parsing:

```bash
python -m unittest discover -s tests
```

## License

Apache License 2.0. See [LICENSE](LICENSE).
