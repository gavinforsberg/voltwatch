"""Exercise Mac source selection and recovery without a physical UPS."""

import csv
import io
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import history
import monitor
from settings import data_directory


class MacMonitorTests(unittest.TestCase):
    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(Path, "home", return_value=Path(home)))
        self.enterContext(patch.object(sys, "platform", "darwin"))
        self.folder = Path(home) / "Library" / "Application Support" / "Voltwatch"
        self.folder.mkdir(parents=True)
        self.config = self.folder / "connection.toml"
        # The developer may have a real connection.toml in the checkout.
        self.enterContext(patch.object(monitor, "default_config", return_value=self.config))

    def test_sources_and_storage(self):
        self.assertEqual(data_directory(), self.folder)
        native = monitor.load_state(None, False, None)
        self.assertTrue(native.native_usb)
        self.assertFalse(native.demo)
        self.assertEqual(native.db.parent, self.folder)
        self.config.write_text('[battery]\noriginal_install = "2020-01-01"')
        self.assertTrue(monitor.load_state(None, False, None).native_usb)
        self.config.write_text('[snmp]\nversion=1\ncommunity="fixture"')
        snmp = monitor.load_state(None, False, None)
        self.assertFalse(snmp.native_usb)
        self.assertFalse(snmp.demo)
        self.assertNotEqual(native.db, snmp.db)
        self.config.write_text("[snmp]\n")
        with self.assertRaisesRegex(ValueError, "user"):
            monitor.load_state(None, False, None)
        self.assertTrue(monitor.load_state(None, True, None).demo)

    def test_usb_reconnect_outage_and_export(self):
        self.config.write_text('[battery]\noriginal_install = "2020-01-01"')
        state = monitor.load_state(None, False, None)
        history.initialize(state.db)
        base = int(time.time()) - 180
        device = {"model": "Smart-UPS 1000", "manufacturer": "APC", "charge": 95}
        readings = [
            dict(device, t=base, status="On utility"),
            ConnectionError("USB disconnected"),
            dict(device, t=base + 120, status="On battery", runtime=16, source_voltage=24.1),
            dict(device, t=base + 180, status="On utility", charging=True),
        ]
        errors = []

        def tick(seconds):
            errors.append(state.error)
            if len(errors) == len(readings):
                raise StopIteration

        with (
            patch.object(monitor.macos_ups, "poll", side_effect=readings),
            patch.object(monitor.time, "sleep", side_effect=tick),
            patch.object(monitor, "poll") as snmp,
            self.assertRaises(StopIteration),
        ):
            monitor.collect(state)
        snmp.assert_not_called()
        self.assertEqual(errors, ["", "USB disconnected", "", ""])
        data = monitor.dashboard(state, 1)
        self.assertEqual((data["vendor"], data["count"]), ("macos", 3))
        self.assertEqual(data["battery_plan"]["estimated_window"], ["2023-01", "2025-01"])
        (episode,) = monitor.outage_history(state)["episodes"]
        self.assertEqual(episode["outcome"], "Utility restored")
        self.assertEqual(episode["initial_runtime"], 16)
        rows = list(csv.DictReader(io.StringIO(monitor.export_csv(state, 1).decode())))
        self.assertEqual(rows[1]["source_voltage"], "24.1")
        self.assertEqual(rows[2]["charging"], "True")
