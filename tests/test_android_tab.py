import json
import os
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

import wifi_scanner
from wifi_scanner import WiFiMapperApp, local_ip_address


APP = QApplication.instance() or QApplication([])

NEXT_PORT = 41000


def position_packet(age_ms=0):
    return {"v": 1, "type": "POSITION_UPDATE", "device_id": "android-phone",
            "seq": 1, "ts_ms": int(time.time() * 1000) - age_ms,
            "xyz": [1.5, 2.5, 0.75], "tracking": "TRACKING"}


def hello_packet():
    return {"v": 1, "type": "PHONE_HELLO", "device_id": "android-phone",
            "seq": 1, "ts_ms": int(time.time() * 1000)}


class FakePhoneSocket:
    """Records what the computer would send back to the phone."""

    def __init__(self):
        self.sent = []

    def sendto(self, data, address):
        self.sent.append((json.loads(data), address))

    def close(self):
        pass


class AndroidTabTests(unittest.TestCase):
    def setUp(self):
        global NEXT_PORT
        NEXT_PORT += 1
        self.window = WiFiMapperApp()
        self.window.grid_fields["port"].setValue(NEXT_PORT)

    def tearDown(self):
        self.window.close()

    def test_esp_settings_are_hidden_for_the_computer_scanner(self):
        window = self.window
        window.source_combo.setCurrentIndex(1)
        self.assertFalse(window.android_device_box.isHidden())
        window.source_combo.setCurrentIndex(0)
        self.assertTrue(window.android_device_box.isHidden())
        self.assertIn("computer's Wi-Fi adapter", window.android_source_hint.text())

    def test_waypoint_id_is_shown_on_both_survey_pages(self):
        window = self.window
        window._grid()
        window.tabs.setCurrentIndex(1)
        window._guide()
        self.assertEqual([block["waypoint"].text() for block in window.status_blocks],
                         ["wp-0001", "wp-0001"])
        window.survey_state = "Running"
        window.position = (0.0, 0.0, 0.0)
        window.grid.mark("wp-0001")
        window._guide()
        self.assertEqual([block["waypoint"].text() for block in window.status_blocks],
                         ["wp-0002", "wp-0002"])
        self.assertTrue(all("wp-0002" in block["guidance"].text()
                            for block in window.status_blocks))

    def test_opening_the_android_tab_starts_listening_and_shows_the_address(self):
        window = self.window
        window.tabs.setCurrentIndex(1)
        self.assertEqual(window.survey_method, 0)
        self.assertIsNotNone(window.udp)
        self.assertEqual(window.udp.port, NEXT_PORT)
        self.assertEqual(window.conn_target.text(),
                         f"{local_ip_address()}   ·   port {NEXT_PORT}")
        self.assertTrue(window.ip_label.text())
        self.assertIn("waiting for the phone", window.conn_status.text())

    def test_computer_scans_wait_for_a_live_phone_position(self):
        window = self.window
        window.tabs.setCurrentIndex(1)
        window._grid()
        window.survey_state = "Running"
        self.assertIsNone(window._scan_position())
        window._packet(position_packet(), ("192.0.2.10", 40000))
        self.assertEqual(window._scan_position(), (1.5, 2.5, 0.75))
        window._packet(position_packet(age_ms=5000), ("192.0.2.10", 40000))
        self.assertIsNone(window._scan_position())

    def test_computer_scan_stores_readings_at_the_phone_position(self):
        window = self.window
        window.tabs.setCurrentIndex(1)
        window._grid()
        window.survey_state = "Running"
        window._packet(position_packet(), ("192.0.2.10", 40000))
        window._host_scan([{"bssid": "AA:BB:CC:DD:EE:FF", "ssid": "Lab",
                            "channel": 6, "rssi": -60}])
        row = window.wireless_measurements["AA:BB:CC:DD:EE:FF"][-1]
        self.assertEqual((row["x"], row["y"], row["z"]), (1.5, 2.5, 0.75))
        self.assertEqual(row["device_id"], "COMPUTER-WIFI")

    def test_the_computer_answers_the_phone_so_it_knows_the_link_is_up(self):
        window = self.window
        window.tabs.setCurrentIndex(1)
        fake = FakePhoneSocket()
        window.udp.sock = fake
        window._packet(hello_packet(), ("192.0.2.10", 40000))
        self.assertEqual([ack["type"] for ack, _ in fake.sent], ["LINK_ACK"])
        self.assertEqual(fake.sent[0][1], ("192.0.2.10", 40000))
        self.assertEqual(window.phone_address, ("192.0.2.10", 40000))
        # The phone sends position packets at 10 Hz; one answer a second is enough.
        window._packet(position_packet(), ("192.0.2.10", 40000))
        self.assertEqual(len(fake.sent), 1)

    def test_starting_the_android_survey_connects_the_computer_scanner(self):
        window = self.window
        window.tabs.setCurrentIndex(1)
        window.source_combo.setCurrentIndex(0)
        window._grid()
        original = wifi_scanner.HostWifiReader

        class FakeReader:
            def __init__(self, on_scan, on_error, interval=0.25):
                self.started = False

            def start(self):
                self.started = True

            def stop(self):
                self.started = False

        wifi_scanner.HostWifiReader = FakeReader
        try:
            window._state("Running")
        finally:
            wifi_scanner.HostWifiReader = original
        self.assertIsNotNone(window.host_reader)
        self.assertTrue(window.host_reader.started)
        self.assertIsNotNone(window.udp)
        self.assertEqual(window.status_blocks[0]["survey"].text(), "Running")


if __name__ == "__main__":
    unittest.main()
