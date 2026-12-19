import csv
import tempfile
import unittest
from pathlib import Path

from host_wifi import parse_airport, parse_netsh, parse_nmcli
from wifi_scanner import save_csv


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


if __name__ == "__main__":
    unittest.main()
