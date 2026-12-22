"""Connection Setup uses the same credentials and battery dates as the live monitor."""

import os
import stat
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from connection_profile import make_profile, read_profile, save_profile
from monitor import load_state


class ConnectionProfileTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.folder / "connection.toml"
        self.snmp = {
            "vendor": "apc",
            "host": "127.0.0.1",
            "port": 161,
            "version": "3",
            "user": "fixture",
            "auth_protocol": "SHA256",
            "auth_password": "  quotes'\"\\test#🔋  ",
            "privacy_password": "test\\only\n\t\x7f@#",
        }

    def test_save_round_trip_and_load_live_profile(self):
        original = self.folder / "import.toml"
        original.write_text(
            'label = "example"\n'
            '[snmp]\nuser="incomplete"\n'
            "[battery]\noriginal_install = 2020-01-01\n"
            'replacement_dates = [2023-02-28, "2024-03-14"]\n'
            '["extra.section"]\n"quoted key" = {checked = true, ratio = 1.5}\n'
            "timestamp = 2024-04-03T16:17:18Z\n",
            encoding="utf-8-sig",
        )
        base = read_profile(original)
        target = make_profile(base, self.snmp)
        save_profile(self.path, target)
        self.assertEqual(read_profile(original)["snmp"], {"user": "incomplete"})
        self.assertEqual(read_profile(self.path), target)
        self.assertEqual(target["battery"]["original_install"], date(2020, 1, 1))
        self.assertEqual(load_state(self.path, False, None).cfg, self.snmp)
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)

    def test_switching_transport_removes_old_secrets(self):
        initial = {"snmp": self.snmp, "battery": {"interval_months": 42}}
        v1 = make_profile(initial, {**self.snmp, "version": 1, "community": "fixture"})
        self.assertNotIn("auth_password", v1["snmp"])
        self.assertNotIn("privacy_password", v1["snmp"])
        save_profile(self.path, v1)
        self.assertEqual(read_profile(self.path), v1)
        v3 = make_profile(v1, {**self.snmp, "community": "fixture", "auth_protocol": "SHA1"})
        self.assertNotIn("community", v3["snmp"])
        save_profile(self.path, make_profile(v3, None))
        self.assertEqual(read_profile(self.path), {"battery": initial["battery"]})
        save_profile(self.path, make_profile({"snmp": self.snmp}, None))
        self.assertEqual(read_profile(self.path), {})

    def test_snmp_validation(self):
        alternate = {
            **self.snmp,
            "vendor": "cyberpower",
            "host": "ups.local",
            "auth_protocol": "SHA",
            "privacy_protocol": "AES-128",
            "auth_password": "12345678",
        }
        self.assertEqual(make_profile({}, alternate)["snmp"], alternate)
        for key, invalid in (
            ("host", "https://localhost:6547"),
            ("host", "localhost:161"),
            ("host", "10.0.0.999"),
            ("host", "-fixture"),
            ("host", "ups..local"),
            ("port", 0),
            ("port", 65536),
            ("auth_protocol", "MD5"),
            ("privacy_protocol", "DES"),
            ("auth_password", "1234567"),
            ("privacy_password", ""),
            ("user", " "),
            ("version", "2c"),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                make_profile({}, {**self.snmp, key: invalid})

    def test_malformed_profiles_do_not_quote_secrets(self):
        for malformed in (
            b'[snmp]\nsecret-marker = "bad',
            b"[snmp]\nsecret-marker = 1\nsecret-marker = 2",
            b'[snmp]\nsecret-marker = "\xff"',
        ):
            self.path.write_bytes(malformed)
            with self.assertRaises(ValueError) as error:
                read_profile(self.path)
            self.assertNotIn("secret-marker", str(error.exception))
            self.assertEqual(self.path.read_bytes(), malformed)

    def test_atomic_failures_leave_previous_profile_and_no_temporary_copy(self):
        self.path.write_bytes(b"[battery]\ninterval_months = 48")
        for operation in ("os.replace", "os.fsync"):
            with self.subTest(operation=operation):
                with (
                    patch(operation, side_effect=OSError("write error")),
                    self.assertRaises(OSError),
                ):
                    save_profile(self.path, {"snmp": self.snmp})
                self.assertEqual(list(self.folder.iterdir()), [self.path])
                self.assertEqual(read_profile(self.path)["battery"]["interval_months"], 48)
        with self.assertRaisesRegex(ValueError, "interval_months"):
            save_profile(self.path, {"battery": {"interval_months": -1}})
        self.assertEqual(read_profile(self.path)["battery"]["interval_months"], 48)
