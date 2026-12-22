import csv
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from wifi_scanner import (
    floor_levels, interpolate_idw, parse_airport, parse_iw, parse_netsh,
    parse_nmcli, rows_on_floor, save_csv, scan_networks, scan_report, to_dbm,
)


class HostWifiParserTests(unittest.TestCase):
    def test_nmcli_unescapes_ssid_and_converts_signal_percentage(self):
        readings = parse_nmcli(
            r"AA\:BB\:CC\:DD\:EE\:FF:Office\: Guest:11:80" + "\n"
        )
        self.assertEqual(readings, [{
            "bssid": "AA:BB:CC:DD:EE:FF",
            "ssid": "Office: Guest",
            "channel": 11,
            "rssi": -44,
        }])

    def test_netsh_reads_each_bssid_and_channel(self):
        output = """\
SSID 1 : Lab
    BSSID 1 : aa:bb:cc:dd:ee:ff
         Signal : 75%
         Channel : 6
"""
        self.assertEqual(parse_netsh(output), [{
            "bssid": "AA:BB:CC:DD:EE:FF",
            "ssid": "Lab",
            "rssi": -48,
            "channel": 6,
        }])

    def test_airport_keeps_native_dbm_rssi(self):
        readings = parse_airport(
            "Network Name AA:BB:CC:DD:EE:FF -67 149 Y US WPA2\n"
        )
        self.assertEqual(readings, [{
            "bssid": "AA:BB:CC:DD:EE:FF",
            "ssid": "Network Name",
            "channel": 149,
            "rssi": -67,
        }])

    def test_ignores_rows_without_valid_access_point_data(self):
        self.assertEqual(parse_nmcli("not a scan row\n"), [])

    def test_to_dbm_keeps_dbm_and_converts_percent(self):
        self.assertEqual(to_dbm(-67), -67)
        self.assertEqual(to_dbm("-55.4"), -55)
        self.assertEqual(to_dbm(80), -44)
        self.assertEqual(to_dbm("75%"), -48)

    def test_parse_iw_reads_ssid_signal_and_channel(self):
        output = (
            "BSS aa:bb:cc:dd:ee:ff(on wlan0)\n"
            "        freq: 2437\n"
            "        SSID: Lab\n"
            "        signal: -67.00 dBm\n"
            "        DS Parameter set: channel 6\n"
            "BSS 11:22:33:44:55:66(on wlan0)\n"
            "        SSID: \n"
            "        signal: -80.00 dBm\n"
        )
        self.assertEqual(parse_iw(output), [
            {"bssid": "AA:BB:CC:DD:EE:FF", "ssid": "Lab",
             "rssi": -67, "channel": 6},
            {"bssid": "11:22:33:44:55:66", "ssid": "",
             "rssi": -80, "channel": None},
        ])

    def test_scan_report_names_adapter_and_counts_access_points(self):
        row = r"AA\:BB\:CC\:DD\:EE\:FF:Lab:6:80" + "\n"
        with mock.patch("wifi_scanner.shutil.which", return_value="/usr/bin/nmcli"), \
                mock.patch("wifi_scanner.wifi_interfaces", return_value=["wlan0"]), \
                mock.patch("wifi_scanner._run", return_value=row) as run:
            readings, note = scan_report("linux")
        self.assertEqual(len(readings), 1)
        self.assertEqual(readings[0]["rssi"], -44)
        self.assertIn("wlan0", note)
        self.assertIn("access points", note)
        self.assertIn("wlan0", run.call_args[0][0])

    def test_scan_report_falls_back_to_iw_when_nmcli_is_missing(self):
        output = (
            "BSS aa:bb:cc:dd:ee:ff(on wlan0)\n"
            "        SSID: Lab\n"
            "        signal: -67.00 dBm\n"
            "        DS Parameter set: channel 6\n"
        )
        which = lambda name: None if name == "nmcli" else "/usr/sbin/iw"
        with mock.patch("wifi_scanner.shutil.which", side_effect=which), \
                mock.patch("wifi_scanner.wifi_interfaces", return_value=["wlan0"]), \
                mock.patch("wifi_scanner._run", return_value=output):
            readings, note = scan_report("linux")
        self.assertEqual(readings[0]["bssid"], "AA:BB:CC:DD:EE:FF")
        self.assertIn("wlan0", note)

    def test_scan_networks_returns_readings_without_the_note(self):
        row = r"AA\:BB\:CC\:DD\:EE\:FF:Lab:6:80" + "\n"
        with mock.patch("wifi_scanner.shutil.which", return_value="/usr/bin/nmcli"), \
                mock.patch("wifi_scanner.wifi_interfaces", return_value=["wlan0"]), \
                mock.patch("wifi_scanner._run", return_value=row):
            readings = scan_networks("linux")
        self.assertEqual(len(readings), 1)

    def test_scan_report_rejects_unknown_system(self):
        with self.assertRaises(RuntimeError):
            scan_report("plan9")

    def test_computer_readings_export_with_source_metadata(self):
        snapshot = {
            "AA:BB:CC:DD:EE:FF": [{
                "bssid": "AA:BB:CC:DD:EE:FF", "x": 1.0, "y": 2.0, "z": 0.0,
                "channel": 11, "rssi": -50, "timestamp": 123.0,
                "device_id": "COMPUTER-WIFI", "mode": "host",
                "position_source": "computer-wifi",
            }]
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "readings.csv"
            save_csv(snapshot, path)
            with path.open(newline="", encoding="utf-8") as handle:
                row = next(csv.DictReader(handle))
        self.assertEqual(row["device_id"], "COMPUTER-WIFI")
        self.assertEqual(row["device_mode"], "host")
        self.assertEqual(row["position_source"], "computer-wifi")


class VisualizationDataTests(unittest.TestCase):
    def test_idw_returns_exact_value_at_measured_coordinate(self):
        result = interpolate_idw([(0, 0), (1, 0)], [-40, -80], [(0, 0)])
        self.assertAlmostEqual(result[0], -40)

    def test_idw_estimate_between_samples_is_weighted_and_bounded(self):
        result = interpolate_idw([(0, 0), (2, 0)], [-40, -80], [(1, 0)])[0]
        self.assertGreater(result, -80)
        self.assertLess(result, -40)

    def test_floor_selector_rounds_levels_and_filters_rows(self):
        rows = [{"z": 0.001, "rssi": -45}, {"z": 2.004, "rssi": -70}]
        self.assertEqual(floor_levels(rows), [0.0, 2.0])
        self.assertEqual(rows_on_floor(rows, 2.0), [rows[1]])
        self.assertEqual(rows_on_floor(rows, None), rows)


if __name__ == "__main__":
    unittest.main()
