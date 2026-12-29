# Recovering Wi-Fi survey data

This guide covers what to save after a crash, how to obtain a crash dump or
other artifact, and how to run the mapper's `recover` tool. Start with the
autosaved CSV whenever possible: it is more reliable than attempting to scan
process memory.

## First: preserve the autosave

The app writes `wifi_map_autosave.csv` in its **working directory** after each
completed waypoint in a mobile grid survey. It is a normal CSV and does not
need the `recover` command.

1. Find the directory from which you launched `python wifi_scanner.py`.
2. Copy `wifi_map_autosave.csv` somewhere safe before restarting the app. A
   later survey can replace that file.
3. Open the copy in the app with **Export survey figure**, or render it from a
   terminal:

   ```bash
   python wifi_scanner.py plot --csv wifi_map_autosave.csv --out recovered.png
   ```

4. To continue using the readings as a new survey file, copy or rename the CSV.
   The app does not automatically reload a previous session or resume waypoint
   progress.

The autosave is updated when a mobile grid waypoint finishes. A crash can
therefore lose readings since the last completed waypoint. For a manual walk, a
stationary survey, or extra protection between checkpoints, press **Export
CSV** regularly and save copies outside the working directory. The regular
export contains the session readings and derived sections; the autosave is
overwritten at the next checkpoint.

## Get a dump or log from the crashed run

`recover` does not make a dump and cannot restore the app's whole session. It
searches bytes from a file you already have. A dump can contain fragments of
Python objects and scan buffers still resident in memory, but data may already
have been discarded or overwritten. A normal Python exception, forced quit,
power loss, or operating-system kill often produces **no core dump**. Set up
crash capture before reproducing a crash if you need a memory image.

### Linux core dumps

Start the app from a terminal with core dumps enabled:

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
the pattern starts with a pipe, the system is handing cores to a collector; on
systemd systems, find and export the crashed process's entry:

```bash
coredumpctl list
coredumpctl info <PID>
coredumpctl dump <PID> --output=wifi_scanner.core
```

Replace `<PID>` with the Python process ID shown for the relevant crash. Some
systems disable core collection or impose size limits; `ulimit` cannot override
those system policies. A text traceback captured from the terminal is useful
for diagnosing the crash, but is not a memory dump.

### Windows Error Reporting local dumps

For future crashes, enable a full local dump for the Python executable. In an
elevated PowerShell window, create a dump folder and configure Windows Error
Reporting:

```powershell
New-Item -ItemType Directory -Force C:\CrashDumps
$key = 'HKLM:\SOFTWARE\Microsoft\Windows\Windows Error Reporting\LocalDumps\python.exe'
New-Item -Path $key -Force
New-ItemProperty -Path $key -Name DumpFolder -PropertyType ExpandString -Value 'C:\CrashDumps' -Force
New-ItemProperty -Path $key -Name DumpType -PropertyType DWord -Value 2 -Force
```

The folder must be writable by the Windows account running the app. If you
launch the GUI with `pythonw.exe` rather than `python.exe`, configure a
`pythonw.exe` subkey instead. After a crash, copy the newly created `.dmp` file
from `C:\CrashDumps`. This setting applies to future crashes; it cannot
recreate a dump for an earlier one.

### macOS and other crash reports

Look for a report for Python in `~/Library/Logs/DiagnosticReports/` (or the
system's configured crash-report location). A `.crash` or `.ips` report is
usually diagnostic text, not a raw process memory image. You can try any report
or log with `recover`, but expect only whatever BSSIDs or supported row text it
actually contains. Do not mistake a traceback or crash report for a complete
recovery source.

## Run recovery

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
