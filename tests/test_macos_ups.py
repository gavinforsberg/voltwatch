"""Mac USB fixtures use the public IOPSKeys.h dictionary conventions."""

import ctypes
import plistlib
import sys
import unittest
from unittest.mock import Mock, call, patch

import macos_ups

USB_UPS = {
    "Type": "UPS",
    "Transport Type": "USB",
    "Name": "Smart-UPS 1000",
    "Vendor ID": 0x051D,
    "Is Present": True,
    "Power Source State": "AC Power",
    "Current Capacity": 1800,
    "Max Capacity": 2000,
    "Is Charging": True,
    "Time to Empty": 0,
}
LAPTOP = {
    "Type": "InternalBattery",
    "Transport Type": "Internal",
    "Power Source State": "Battery Power",
    "Current Capacity": 45,
    "Max Capacity": 100,
    "Time to Empty": 210,
    "Hardware Serial Number": "internal-only",
}


class MacUSBTests(unittest.TestCase):
    def poll(self, *sources):
        with patch.object(macos_ups, "_power_sources", return_value=list(sources)):
            return macos_ups.poll()

    def test_utility_reading_ignores_internal_battery(self):
        row = self.poll(LAPTOP, USB_UPS, {"Type": "Accessory", "Transport Type": "USB"})
        self.assertIsInstance(row.pop("t"), int)
        self.assertEqual(
            row,
            {
                "manufacturer": "APC",
                "model": "Smart-UPS 1000",
                "status": "On utility",
                "charge": 90,
                "charging": True,
            },
        )

    def test_discharge_units_and_health(self):
        source = {
            **USB_UPS,
            "Power Source State": "Battery Power",
            "Is Charging": False,
            "Vendor ID": 0x0764,
            "Name": "CP1000AVRLCDa",
            "Hardware Serial Number": "fixture",
            "Time to Empty": 17,
            "Voltage": 24300,
            "Temperature": 23,
            "BatteryHealth": "Good",
        }
        row = self.poll(source, LAPTOP)
        self.assertEqual(row["manufacturer"], "CyberPower")
        self.assertEqual(row["serial"], "fixture")
        self.assertEqual(row["status"], "On battery")
        self.assertEqual(row["runtime"], 17)
        self.assertIs(row["charging"], False)
        self.assertEqual(row["temperature"], 23)
        self.assertEqual(row["source_voltage"], 24.3)
        self.assertEqual(row["battery"], 2)
        self.assertEqual(self.poll(source | {"Internal Failure": True})["battery"], 4)
        self.assertNotIn("replace", row)

    def test_unknown_values_do_not_invent_readings(self):
        row = self.poll({"Type": "UPS", "Power Source State": "Unknown", "Time to Empty": 20})
        self.assertEqual(row["status"], "Unknown")
        self.assertNotIn("runtime", row)
        self.assertNotIn("manufacturer", row)
        self.assertNotIn("charging", row)
        self.assertNotIn("battery", row)
        for current, capacity in [
            (False, 100),
            (50, 0),
            (101, 100),
            (-1, 100),
            (None, 100),
            (1, None),
            (float("nan"), 100),
        ]:
            with self.subTest(current=current, capacity=capacity):
                row = self.poll(
                    {"Type": "UPS", "Current Capacity": current, "Max Capacity": capacity}
                )
                self.assertNotIn("charge", row)
        source = USB_UPS | {
            "Power Source State": "Battery Power",
            "Is Charging": False,
            "Current Capacity": 0,
        }
        row = self.poll(source)
        self.assertEqual((row["runtime"], row["charge"]), (0, 0))
        self.assertNotIn("runtime", self.poll(source | {"Time to Empty": -1}))
        self.assertNotIn("runtime", self.poll(source | {"Is Charging": True}))

    def test_unavailable_or_ambiguous_device(self):
        for sources in [
            [],
            [LAPTOP],
            [USB_UPS, USB_UPS],
            [{"Transport Type": "USB"}],
            [USB_UPS | {"Transport Type": "Ethernet"}],
            [USB_UPS | {"Is Present": False}],
            [USB_UPS | {"Power Source State": "Off Line"}],
        ]:
            with self.subTest(sources=sources), self.assertRaises(ConnectionError):
                self.poll(*sources)

    def test_native_api_ownership_and_plist_decoding(self):
        io, cf = Mock(), Mock()
        io.IOPSCopyPowerSourcesInfo.return_value = 1
        io.IOPSCopyPowerSourcesList.return_value = 2
        cf.CFArrayGetCount.return_value = 1
        cf.CFArrayGetValueAtIndex.return_value = 3
        io.IOPSGetPowerSourceDescription.return_value = 4
        cf.CFPropertyListCreateData.return_value = 5
        raw = plistlib.dumps(USB_UPS, fmt=plistlib.FMT_BINARY)
        buffer = ctypes.create_string_buffer(raw)
        cf.CFDataGetBytePtr.return_value = ctypes.addressof(buffer)
        cf.CFDataGetLength.return_value = len(raw)
        with (
            patch.object(sys, "platform", "darwin"),
            patch.object(ctypes, "CDLL", side_effect=[io, cf]),
        ):
            self.assertEqual(macos_ups._power_sources(), [USB_UPS])
        io.IOPSGetPowerSourceDescription.assert_called_once_with(1, 3)
        self.assertEqual(cf.CFRelease.call_args_list, [call(5), call(2), call(1)])
        cf.CFRelease.reset_mock()
        cf.CFPropertyListCreateData.return_value = None
        with (
            patch.object(sys, "platform", "darwin"),
            patch.object(ctypes, "CDLL", side_effect=[io, cf]),
        ):
            with self.assertRaises(ConnectionError):
                macos_ups._power_sources()
        self.assertEqual(cf.CFRelease.call_args_list, [call(2), call(1)])

    @unittest.skipUnless(sys.platform == "darwin", "requires Apple frameworks")
    def test_real_power_source_api(self):
        self.assertIsInstance(macos_ups._power_sources(), list)
