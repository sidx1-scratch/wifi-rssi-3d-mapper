"""Operating-system Wi-Fi scans for collecting RSSI without an ESP board."""

import platform
import re
import shutil
import subprocess


_BSSID = re.compile(r"(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}")


def _split_nmcli_row(line):
    fields = []
    current = []
    escaped = False
    for character in line:
        if escaped:
            current.append(character)
            escaped = False
        elif character == "\\":
            escaped = True
        elif character == ":":
            fields.append("".join(current))
            current = []
        else:
            current.append(character)
    fields.append("".join(current))
    return fields


def parse_nmcli(output):
    readings = []
    for line in output.splitlines():
        fields = _split_nmcli_row(line)
        if len(fields) != 4 or not _BSSID.fullmatch(fields[0]):
            continue
        try:
            channel, signal = int(fields[2]), int(fields[3])
        except ValueError:
            continue
        readings.append({
            "bssid": fields[0].upper(),
            "ssid": fields[1],
            "channel": channel,
            "rssi": round(-100 + signal * 0.7),
        })
    return readings


def parse_netsh(output):
    readings = []
    current_ssid = ""
    current = None
    for line in output.splitlines():
        ssid = re.match(r"\s*SSID\s+\d+\s*:\s*(.*)", line)
        if ssid:
            current_ssid = ssid.group(1).strip()
            continue
        bssid = re.match(r"\s*BSSID\s+\d+\s*:\s*(" + _BSSID.pattern + r")", line, re.I)
        if bssid:
            current = {"bssid": bssid.group(1).upper(), "ssid": current_ssid}
            continue
        if current is None:
            continue
        signal = re.match(r"\s*Signal\s*:\s*(\d+)%", line, re.I)
        channel = re.match(r"\s*Channel\s*:\s*(\d+)", line, re.I)
        if signal:
            current["rssi"] = round(-100 + int(signal.group(1)) * 0.7)
        elif channel:
            current["channel"] = int(channel.group(1))
        if "rssi" in current and "channel" in current:
            readings.append(current)
            current = None
    return readings


def parse_airport(output):
    readings = []
    for line in output.splitlines():
        match = _BSSID.search(line)
        if not match:
            continue
        fields = line[match.end():].split()
        if len(fields) < 2:
            continue
        try:
            rssi, channel = int(fields[0]), int(fields[1])
        except ValueError:
            continue
        readings.append({
            "bssid": match.group(0).upper(),
            "ssid": line[:match.start()].strip(),
            "channel": channel,
            "rssi": rssi,
        })
    return readings


def _run(command):
    result = subprocess.run(
        command, capture_output=True, text=True, timeout=20, check=False
    )
    if result.returncode:
        error = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(error or "Wi-Fi scan command failed")
    return result.stdout


def scan_networks(system=None):
    """Scan nearby access points using the host OS's built-in Wi-Fi tools."""
    system = (system or platform.system()).lower()
    if system == "linux":
        if not shutil.which("nmcli"):
            raise RuntimeError("Computer Wi-Fi scanning on Linux requires NetworkManager (nmcli).")
        return parse_nmcli(_run([
            "nmcli", "--terse", "--escape", "yes", "--fields",
            "BSSID,SSID,CHAN,SIGNAL", "device", "wifi", "list", "--rescan", "auto",
        ]))
    if system == "windows":
        return parse_netsh(_run(["netsh", "wlan", "show", "networks", "mode=bssid"]))
    if system == "darwin":
        airport = "/System/Library/PrivateFrameworks/Apple80211.framework/Versions/Current/Resources/airport"
        if not shutil.which(airport):
            raise RuntimeError(
                "The macOS airport scan utility is unavailable on this version of macOS."
            )
        return parse_airport(_run([airport, "-s"]))
    raise RuntimeError(f"Computer Wi-Fi scanning is not supported on {platform.system()}.")
