import csv
import tempfile
import unittest
from pathlib import Path

from plot_csv import load_csv, load_sections, save_figure
from wifi_scanner import access_point_rows, heatmap_rows, save_csv


def sample_snapshot():
    rows = []
    for index, (x, y, rssi) in enumerate([
        (0.0, 0.0, -45), (1.0, 0.0, -55), (0.0, 1.0, -65),
        (1.0, 1.0, -75), (2.0, 2.0, -85),
    ]):
        rows.append({
            "bssid": "AA:BB:CC:DD:EE:FF", "x": x, "y": y, "z": 0.0,
            "channel": 6, "rssi": rssi, "timestamp": 1000.0 + index,
            "device_id": "USB-ESP", "mode": "mobile",
            "position_source": "manual", "ssid": "Lab",
        })
    other = [dict(rows[0], bssid="11:22:33:44:55:66", x=0.5, y=0.5,
                  rssi=-70, ssid="")]
    return {"AA:BB:CC:DD:EE:FF": rows, "11:22:33:44:55:66": other}


class ExportSectionTests(unittest.TestCase):
    def test_access_point_rows_summarise_reads_and_centroid(self):
        rows = access_point_rows(sample_snapshot())
        self.assertEqual([row["bssid"] for row in rows],
                         ["11:22:33:44:55:66", "AA:BB:CC:DD:EE:FF"])
        named = rows[1]
        self.assertEqual(named["ssid"], "Lab")
        self.assertEqual(named["readings"], 5)
        self.assertEqual(named["channel"], 6)
        self.assertEqual(named["min_rssi_dbm"], -85)
        self.assertEqual(named["max_rssi_dbm"], -45)
        self.assertAlmostEqual(named["x_m"], 0.8)

    def test_heatmap_rows_cover_each_floor(self):
        snapshot = sample_snapshot()
        snapshot["AA:BB:CC:DD:EE:FF"] = [
            dict(row, z=2.0) for row in snapshot["AA:BB:CC:DD:EE:FF"]
        ]
        snapshot["11:22:33:44:55:66"] = [
            dict(snapshot["11:22:33:44:55:66"][0], x=x, y=y, rssi=rssi)
            for x, y, rssi in ((0.5, 0.5, -70), (1.5, 0.5, -72), (0.5, 1.5, -74))
        ]
        rows = heatmap_rows(snapshot, steps=6)
        floors = {row["floor_z"] for row in rows}
        self.assertEqual(floors, {0.0, 2.0})
        self.assertEqual(len([row for row in rows if row["floor_z"] == 2.0]), 36)
        estimates = [row["est_rssi_dbm"] for row in rows if row["floor_z"] == 2.0]
        self.assertTrue(all(-85 <= value <= -45 for value in estimates))

    def test_save_csv_appends_sections_after_the_readings(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "map.csv"
            save_csv(sample_snapshot(), path)
            sections = load_sections(path)
            with path.open(newline="", encoding="utf-8") as handle:
                first = next(csv.DictReader(handle))
        self.assertEqual(len(sections["readings"]), 6)
        self.assertEqual(len(sections["access_points"]), 2)
        self.assertGreater(len(sections["heatmap"]), 0)
        self.assertEqual(first["bssid"], "AA:BB:CC:DD:EE:FF")
        self.assertEqual(first["ssid"], "Lab")

    def test_plot_reads_legacy_and_sectioned_files(self):
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            legacy = directory / "legacy.csv"
            with legacy.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.writer(handle)
                writer.writerow(["bssid", "x_m", "y_m", "z_m", "channel",
                                 "rssi_dbm", "unix_time"])
                writer.writerow(["AA:BB:CC:DD:EE:FF", 0, 0, 0, 6, -50, 1000.0])
            legacy_sections = load_sections(legacy)
            self.assertEqual(len(legacy_sections["readings"]), 1)
            self.assertEqual(legacy_sections["access_points"], [])

            sectioned = directory / "map.csv"
            save_csv(sample_snapshot(), sectioned)
            data = load_csv(sectioned)
            self.assertEqual(len(data["bssid"]), 6)
            self.assertEqual(data["ssid"][0], "Lab")

            out = save_figure(sectioned, directory / "figure.png")
            self.assertTrue(Path(out).exists())

    def test_figure_renders_from_readings_only_csv(self):
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            path = directory / "readings.csv"
            save_csv(sample_snapshot(), path)
            text = path.read_text(encoding="utf-8")
            trimmed = text.split("\n# access_points")[0]
            path.write_text(trimmed, encoding="utf-8")
            out = save_figure(path, directory / "legacy.png")
            self.assertTrue(Path(out).exists())


if __name__ == "__main__":
    unittest.main()
