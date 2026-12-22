#!/usr/bin/env python3
"""
Visualize a wifi_map.csv file as a multi-panel PNG figure.

Usage:
    python plot_csv.py                          # defaults to wifi_map.csv
    python plot_csv.py --csv data.csv --out img.png

Generates four subplots:
  1. 3D scatter (colour = RSSI)
  2. Mean RSSI heat-map per (X, Y) position
  3. RSSI distribution histogram
  4. RSSI over time per AP (line chart)

Dependencies: matplotlib, numpy  (no pandas required)
"""

import argparse
import csv
import sys
from collections import defaultdict
from pathlib import Path

try:
    import matplotlib.pyplot as plt
    from matplotlib.colors import Normalize
    import numpy as np
except ImportError:
    sys.exit("matplotlib and numpy are required.  pip install matplotlib numpy")


def load_csv(path):
    """Return dict of lists: {col_name: [values]}."""
    data = defaultdict(list)
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            data["bssid"].append(row["bssid"])
            data["x_m"].append(float(row["x_m"]))
            data["y_m"].append(float(row["y_m"]))
            data["z_m"].append(float(row["z_m"]))
            data["channel"].append(int(row["channel"]))
            data["rssi_dbm"].append(int(row["rssi_dbm"]))
            data["unix_time"].append(float(row["unix_time"]))
    return data


def save_figure(csv_path, out_path):
    """Write the four-panel survey figure and return the output path."""
    csv_path = Path(csv_path)
    out_path = Path(out_path)
    if not csv_path.exists():
        raise FileNotFoundError(csv_path)
    d = load_csv(csv_path)
    out = _render(d, out_path)
    return str(out.resolve())


def _render(d, out_path):
    n = len(d["bssid"])
    if n == 0:
        raise ValueError("CSV is empty.")

    xs = np.array(d["x_m"])
    ys = np.array(d["y_m"])
    zs = np.array(d["z_m"])
    rssis = np.array(d["rssi_dbm"])
    times = np.array(d["unix_time"])
    bssids_all = d["bssid"]

    t0 = times.min()
    minutes = (times - t0) / 60.0

    unique_bssids = sorted(set(bssids_all))
    cmap = plt.cm.turbo
    colors = {b: cmap(i / max(len(unique_bssids) - 1, 1))
              for i, b in enumerate(unique_bssids)}

    fig = plt.figure(figsize=(18, 14))
    fig.suptitle("Wi-Fi RSSI Survey Visualization", fontsize=18,
                 fontweight="bold", y=0.98)

    norm = Normalize(vmin=rssis.min() - 2, vmax=rssis.max() + 2)

    # ── 1. 3D Scatter ───────────────────────────────────────────
    ax1 = fig.add_subplot(2, 2, 1, projection="3d")
    sc = ax1.scatter(xs, ys, zs, c=rssis, cmap="turbo", norm=norm,
                     s=18, alpha=0.7)
    ax1.set_xlabel("X (m)")
    ax1.set_ylabel("Y (m)")
    ax1.set_zlabel("Z (m)")
    ax1.set_title("3D RSSI Map")
    ax1.view_init(elev=27, azim=-55)
    fig.colorbar(sc, ax=ax1, shrink=0.65, label="RSSI (dBm)")

    # ── 2. Mean RSSI heat-map (X vs Y) ──────────────────────────
    ax2 = fig.add_subplot(2, 2, 2)
    pos_rssi = defaultdict(list)
    for i in range(n):
        pos_rssi[(xs[i], ys[i])].append(rssis[i])
    px, py, pr = [], [], []
    for (x, y), vals in pos_rssi.items():
        px.append(x)
        py.append(y)
        pr.append(np.mean(vals))
    scatter2 = ax2.scatter(px, py, c=pr, cmap="turbo", norm=norm,
                           s=250, edgecolors="black", linewidths=0.5,
                           marker="s")
    ax2.set_xlabel("X (m)")
    ax2.set_ylabel("Y (m)")
    ax2.set_title("Mean RSSI per Position (top-down)")
    ax2.set_aspect("equal")
    fig.colorbar(scatter2, ax=ax2, label="Mean RSSI (dBm)")

    # ── 3. RSSI histogram ───────────────────────────────────────
    ax3 = fig.add_subplot(2, 2, 3)
    for b in unique_bssids:
        vals = [rssis[i] for i in range(n) if bssids_all[i] == b]
        ax3.hist(vals, bins=20, alpha=0.55, label=b[-5:],
                 color=colors[b], edgecolor="white", linewidth=0.3)
    ax3.set_xlabel("RSSI (dBm)")
    ax3.set_ylabel("Count")
    ax3.set_title("RSSI Distribution by AP")
    ax3.legend(fontsize=6, ncol=2)

    # ── 4. RSSI over time ───────────────────────────────────────
    ax4 = fig.add_subplot(2, 2, 4)
    for b in unique_bssids:
        idxs = [i for i in range(n) if bssids_all[i] == b]
        t = [minutes[i] for i in idxs]
        r = [rssis[i] for i in idxs]
        order = np.argsort(t)
        t = np.array(t)[order]
        r = np.array(r)[order]
        ax4.plot(t, r, marker=".", markersize=2, alpha=0.6,
                 label=b[-5:], color=colors[b], linewidth=0.8)
    ax4.set_xlabel("Time (minutes)")
    ax4.set_ylabel("RSSI (dBm)")
    ax4.set_title("RSSI Over Time")
    ax4.legend(fontsize=6, ncol=2)
    ax4.grid(True, alpha=0.3)

    fig.tight_layout(rect=[0, 0, 1, 0.95])
    out = Path(out_path)
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return out


def main():
    import matplotlib
    matplotlib.use("Agg", force=False)
    ap = argparse.ArgumentParser(description="Plot wifi_map.csv data.")
    ap.add_argument("--csv", default="wifi_map.csv", help="Input CSV file")
    ap.add_argument("--out", default="wifi_rssi_visualization.png",
                    help="Output PNG path")
    args = ap.parse_args()
    try:
        saved = save_figure(args.csv, args.out)
    except FileNotFoundError:
        sys.exit(f"File not found: {args.csv}")
    except ValueError as exc:
        sys.exit(str(exc))
    print(f"Saved → {saved}")


if __name__ == "__main__":
    main()
