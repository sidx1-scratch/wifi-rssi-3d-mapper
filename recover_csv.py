#!/usr/bin/env python3
"""Pull Wi-Fi readings back out of a core dump or memory image."""

import argparse
import csv
import re
import sys
from pathlib import Path

BSSID_RE = re.compile(rb"([0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){5})")
CSV_ROW_RE = re.compile(
    rb"([0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){5}),"
    rb"(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?),"
    rb"(\d+),(-?\d+),(\d+(?:\.\d+)?)"
)
AP_ROW_RE = re.compile(
    rb"AP,([0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){5}),(\d+),(-?\d+)"
)


def recover_dump(dump_path, out_path):
    """Write recovered rows. Returns (count, kind) where kind is 'reading' or 'bssid'."""
    data = Path(dump_path).read_bytes()
    csv_rows = [
        {
            "bssid": match.group(1).decode().upper(),
            "x": match.group(2).decode(),
            "y": match.group(3).decode(),
            "z": match.group(4).decode(),
            "channel": match.group(5).decode(),
            "rssi": match.group(6).decode(),
            "timestamp": match.group(7).decode(),
        }
        for match in CSV_ROW_RE.finditer(data)
    ]
    ap_rows = [
        {
            "bssid": match.group(1).decode().upper(),
            "x": "",
            "y": "",
            "z": "",
            "channel": match.group(2).decode(),
            "rssi": match.group(3).decode(),
            "timestamp": "",
        }
        for match in AP_ROW_RE.finditer(data)
    ]
    rows = csv_rows or ap_rows
    kind = "reading"
    if not rows:
        seen = []
        for match in BSSID_RE.finditer(data):
            bssid = match.group(1).decode().upper()
            if bssid not in seen:
                seen.append(bssid)
        rows = [
            {"bssid": bssid, "x": "", "y": "", "z": "", "channel": "", "rssi": "", "timestamp": ""}
            for bssid in seen
        ]
        kind = "bssid"
    output = Path(out_path)
    with output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["bssid", "x_m", "y_m", "z_m", "channel", "rssi_dbm", "unix_time"],
        )
        writer.writeheader()
        for row in rows:
            writer.writerow({
                "bssid": row["bssid"],
                "x_m": row["x"],
                "y_m": row["y"],
                "z_m": row["z"],
                "channel": row["channel"],
                "rssi_dbm": row["rssi"],
                "unix_time": row["timestamp"],
            })
    return len(rows), kind


def main():
    parser = argparse.ArgumentParser(description="Recover Wi-Fi readings from a dump.")
    parser.add_argument("dump", nargs="?", help="Core dump or memory image")
    parser.add_argument("--out", default="wifi_map_recovered.csv")
    args = parser.parse_args()
    dump = args.dump or str(Path.home() / "wifi_backup.142294")
    try:
        count, kind = recover_dump(dump, args.out)
    except OSError as exc:
        sys.exit(str(exc))
    print(f"Recovered {count} {kind} rows → {Path(args.out).resolve()}")


if __name__ == "__main__":
    main()
