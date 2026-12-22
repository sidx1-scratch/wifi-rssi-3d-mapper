#!/usr/bin/env python3
"""
Visualize a wifi_map.csv file as a multi-panel PNG figure.

Usage:
    python plot_csv.py                          # defaults to wifi_map.csv
    python plot_csv.py --csv data.csv --out img.png

Generates six subplots:
  1. 3D scatter (colour = RSSI)
  2. Signal-strength heat-map per floor (IDW grid from the export)
  3. RSSI distribution histogram
  4. RSSI over time per AP (line chart)
  5. Access-point summary (mean RSSI and readings per AP)
  6. Access-point positions (top-down)

An export written by wifi_scanner.py carries three blocks separated by blank
lines and `# section` markers: the readings, the access-point summary and the
heat-map grid. Older CSVs that only hold readings still load; the heat-map and
the access-point panels are then recomputed from the readings.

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


SECTION_KEYS = {"access_points": "access_points", "heatmap": "heatmap"}
BASE_NUMERIC = ("x_m", "y_m", "z_m", "channel", "rssi_dbm", "unix_time")
RSSI_NORM = (-90, -40)


def load_sections(path):
    """Split an export into {"readings", "access_points", "heatmap"} row dicts."""
    sections = {"readings": [], "access_points": [], "heatmap": []}
    current, header = "readings", None
    with open(path, newline="", encoding="utf-8") as handle:
        for raw in csv.reader(handle):
            if not raw or not any(cell.strip() for cell in raw):
                continue
            first = raw[0].lstrip()
            if first.startswith("#"):
                current = SECTION_KEYS.get(first[1:].strip().lower(), current)
                header = None
                continue
            if header is None:
                header = [cell.strip() for cell in raw]
                continue
            row = {key: value.strip() for key, value in zip(header, raw)}
            if current == "readings":
                if row.get("bssid"):
                    sections["readings"].append(row)
            else:
                sections[current].append(row)
    return sections


def load_csv(path):
    """Return dict of lists for the readings block: {col_name: [values]}."""
    data = defaultdict(list)
    for row in load_sections(path)["readings"]:
        try:
            values = [float(row[key]) for key in BASE_NUMERIC]
        except (KeyError, TypeError, ValueError):
            continue
        data["bssid"].append(row.get("bssid", ""))
        data["ssid"].append(row.get("ssid", ""))
        for key, value in zip(BASE_NUMERIC, values):
            data[key].append(value)
    return data


def save_figure(csv_path, out_path):
    """Write the six-panel survey figure and return the output path."""
    csv_path = Path(csv_path)
    out_path = Path(out_path)
    if not csv_path.exists():
        raise FileNotFoundError(csv_path)
    sections = load_sections(csv_path)
    d = load_csv(csv_path)
    out = _render(d, out_path, sections)
    return str(out.resolve())


def _ap_summary(d, sections):
    """Per-AP rows: bssid, ssid, mean RSSI, readings and top-down centroid."""
    summary = []
    for row in sections.get("access_points", []):
        try:
            summary.append({
                "bssid": row["bssid"],
                "ssid": row.get("ssid", ""),
                "mean": float(row["mean_rssi_dbm"]),
                "count": int(float(row["readings"])),
                "x": float(row["x_m"]),
                "y": float(row["y_m"]),
            })
        except (KeyError, TypeError, ValueError):
            continue
    if summary:
        return summary

    grouped = defaultdict(list)
    for i, bssid in enumerate(d["bssid"]):
        grouped[bssid].append(i)
    for bssid, idxs in grouped.items():
        rssis = [d["rssi_dbm"][i] for i in idxs]
        summary.append({
            "bssid": bssid,
            "ssid": next((d["ssid"][i] for i in idxs if d["ssid"][i]), ""),
            "mean": float(np.mean(rssis)),
            "count": len(idxs),
            "x": float(np.mean([d["x_m"][i] for i in idxs])),
            "y": float(np.mean([d["y_m"][i] for i in idxs])),
        })
    return summary


def _heatmap_floor(sections, zs):
    """Rows of the exported IDW grid for the floor with the most readings."""
    by_floor = defaultdict(list)
    for row in sections.get("heatmap", []):
        try:
            by_floor[round(float(row["floor_z"]), 2)].append(
                (float(row["x_m"]), float(row["y_m"]), float(row["est_rssi_dbm"]))
            )
        except (KeyError, TypeError, ValueError):
            continue
    if not by_floor:
        return None
    counts = defaultdict(int)
    for z in zs:
        counts[round(float(z), 2)] += 1
    floor = max(by_floor, key=lambda level: (counts.get(level, 0), len(by_floor[level])))
    return floor, by_floor[floor]


def _label(item):
    ssid = item.get("ssid") or ""
    return f"{ssid} · {item['bssid'][-5:]}" if ssid else item["bssid"]


def _render(d, out_path, sections=None):
    sections = sections or {}
    n = len(d["bssid"])
    if n == 0:
        raise ValueError("CSV is empty.")

    xs = np.array(d["x_m"])
    ys = np.array(d["y_m"])
    zs = np.array(d["z_m"])
    rssis = np.array(d["rssi_dbm"])
    times = np.array(d["unix_time"])
    bssids_all = d["bssid"]
    ssids_all = d.get("ssid", [""] * n)

    t0 = times.min()
    minutes = (times - t0) / 60.0

    unique_bssids = sorted(set(bssids_all))
    cmap = plt.cm.turbo
    colors = {b: cmap(i / max(len(unique_bssids) - 1, 1))
              for i, b in enumerate(unique_bssids)}

    fig = plt.figure(figsize=(20, 12))
    fig.suptitle("Wi-Fi RSSI Survey Visualization", fontsize=18,
                 fontweight="bold", y=0.98)

    norm = Normalize(vmin=rssis.min() - 2, vmax=rssis.max() + 2)
    rssi_norm = Normalize(vmin=RSSI_NORM[0], vmax=RSSI_NORM[1])

    # ── 1. 3D Scatter ───────────────────────────────────────────
    ax1 = fig.add_subplot(2, 3, 1, projection="3d")
    sc = ax1.scatter(xs, ys, zs, c=rssis, cmap="turbo", norm=norm,
                     s=18, alpha=0.7)
    ax1.set_xlabel("X (m)")
    ax1.set_ylabel("Y (m)")
    ax1.set_zlabel("Z (m)")
    ax1.set_title("3D RSSI Map")
    ax1.view_init(elev=27, azim=-55)
    fig.colorbar(sc, ax=ax1, shrink=0.65, label="RSSI (dBm)")

    # ── 2. Signal-strength heat-map (top-down) ──────────────────
    ax2 = fig.add_subplot(2, 3, 2)
    floor_grid = _heatmap_floor(sections, zs)
    if floor_grid:
        floor, points = floor_grid
        hx = np.array([point[0] for point in points])
        hy = np.array([point[1] for point in points])
        hv = np.array([point[2] for point in points])
        levels = np.linspace(RSSI_NORM[0], RSSI_NORM[1], 11)
        if len(hv) >= 3 and np.unique(np.column_stack((hx, hy)), axis=0).shape[0] >= 3:
            mesh = ax2.tricontourf(hx, hy, hv, levels=levels, cmap="RdYlGn",
                                   alpha=.85)
            fig.colorbar(mesh, ax=ax2, label="Estimated RSSI (dBm)")
            ax2.scatter(xs, ys, c=rssis, cmap="RdYlGn", norm=rssi_norm, s=14,
                        edgecolors="#20242b", linewidths=.35)
            ax2.set_title(f"Signal Heat-map · floor Z = {floor:g} m")
    if not floor_grid or not ax2.collections:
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
        ax2.set_title("Mean RSSI per Position (top-down)")
        fig.colorbar(scatter2, ax=ax2, label="Mean RSSI (dBm)")
    ax2.set_xlabel("X (m)")
    ax2.set_ylabel("Y (m)")
    ax2.set_aspect("equal")

    # ── 3. RSSI histogram ───────────────────────────────────────
    ax3 = fig.add_subplot(2, 3, 3)
    for b in unique_bssids:
        vals = [rssis[i] for i in range(n) if bssids_all[i] == b]
        ax3.hist(vals, bins=20, alpha=0.55, label=b[-5:],
                 color=colors[b], edgecolor="white", linewidth=0.3)
    ax3.set_xlabel("RSSI (dBm)")
    ax3.set_ylabel("Count")
    ax3.set_title("RSSI Distribution by AP")
    ax3.legend(fontsize=6, ncol=2)

    # ── 4. RSSI over time ───────────────────────────────────────
    ax4 = fig.add_subplot(2, 3, 4)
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

    # ── 5. Access-point summary ─────────────────────────────────
    ax5 = fig.add_subplot(2, 3, 5)
    summary = sorted(_ap_summary(d, sections), key=lambda item: item["mean"])
    if summary:
        positions = range(len(summary))
        ax5.barh(list(positions), [item["mean"] for item in summary],
                 color=[cmap(i / max(len(summary) - 1, 1)) for i in positions],
                 edgecolor="black", linewidth=.4)
        ax5.set_yticks(list(positions), [_label(item) for item in summary],
                       fontsize=6)
        for index, item in enumerate(summary):
            ax5.text(item["mean"] + 0.8, index, f"{item['count']} readings",
                     va="center", fontsize=6)
        ax5.set_xlim(min(item["mean"] for item in summary) - 15, -30)
    ax5.set_xlabel("Mean RSSI (dBm)")
    ax5.set_title("Access Points")
    ax5.grid(True, axis="x", alpha=0.3)

    # ── 6. Access-point positions (top-down) ────────────────────
    ax6 = fig.add_subplot(2, 3, 6)
    if summary:
        counts = [item["count"] for item in summary]
        sizes = 40 + 160 * (np.array(counts) - min(counts)) / max(
            max(counts) - min(counts), 1)
        sc6 = ax6.scatter([item["x"] for item in summary],
                          [item["y"] for item in summary],
                          c=[item["mean"] for item in summary],
                          cmap="RdYlGn", norm=rssi_norm, s=sizes,
                          edgecolors="black", linewidths=.6)
        fig.colorbar(sc6, ax=ax6, label="Mean RSSI (dBm)")
        for item in summary:
            ax6.annotate(_label(item), (item["x"], item["y"]),
                         textcoords="offset points", xytext=(0, 7),
                         ha="center", fontsize=6)
    ax6.set_xlabel("X (m)")
    ax6.set_ylabel("Y (m)")
    ax6.set_title("Access Point Positions")
    ax6.set_aspect("equal")
    ax6.grid(True, alpha=0.3)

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
