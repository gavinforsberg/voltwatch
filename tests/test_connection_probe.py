"""Connection checks must read actual devices without touching the saved connection."""

import asyncio
import importlib.util
import unittest
from unittest.mock import patch

import connection_probe as probe

PROFILE = {
    "vendor": "apc",
    "version": 3,
    "user": "fixture",
    "auth_password": "test-auth",
    "privacy_password": "test-privacy",
}


class ProbeTests(unittest.TestCase):
    def test_empty_profile_does_not_select_demo_or_usb(self):
        with patch("monitor.poll") as poll, patch("macos_ups.poll") as usb:
            with self.assertRaisesRegex(ValueError, "user"):
                probe.test_connection({})
            poll.assert_not_called()
            usb.assert_not_called()

    def test_usb_and_offline_guidance(self):
        row = {"model": "Smart-UPS 1000", "status": "On battery", "charge": 0}
        with patch("macos_ups.poll", return_value=row), patch("monitor.poll") as poll:
            summary = probe.test_connection(None)
            self.assertIn("Smart-UPS 1000", summary)
            self.assertIn("On battery", summary)
            self.assertIn("0% charge", summary)
            poll.assert_not_called()
        with patch("macos_ups.poll", side_effect=ConnectionError("No USB UPS")):
            with self.assertRaisesRegex(ConnectionError, "No USB UPS"):
                probe.test_connection(None)

    def test_only_metadata_is_not_a_reading(self):
        row = {"t": 123, "comm": 1, "model": " ", "status": "Unknown", "charge": -1}
        with patch("monitor.poll", return_value=row) as poll:
            with self.assertRaisesRegex(ConnectionError, "No UPS"):
                probe.test_connection(PROFILE)
            poll.assert_awaited_once_with(PROFILE, probe=True)

    def test_echoed_secrets_do_not_appear_in_summary(self):
        row = {"model": PROFILE["auth_password"], "charge": 91}
        with patch("monitor.poll", return_value=row):
            self.assertEqual(probe.test_connection(PROFILE), "Connected · 91% charge")

    def test_deadline_cancels_slow_poll(self):
        async def wait(*args, **kwargs):
            await asyncio.sleep(60)

        with patch.object(probe, "TIMEOUT_SECONDS", 0.01), patch("monitor.poll", wait):
            with self.assertRaisesRegex(ConnectionError, "No reply"):
                probe.test_connection(PROFILE)

    def test_diagnostics_never_echo_credentials(self):
        for error, hint in [
            (ConnectionError(f"SNMP WrongDigest {PROFILE}"), "authentication"),
            (ConnectionError(f"SNMP RequestTimedOut {PROFILE}"), "UDP"),
            (RuntimeError(str(PROFILE)), "SNMP"),
        ]:
            with self.subTest(hint=hint), patch("monitor.poll", side_effect=error):
                with self.assertRaisesRegex(ConnectionError, hint) as caught:
                    probe.test_connection(PROFILE)
                self.assertNotIn(PROFILE["auth_password"], str(caught.exception))
                self.assertNotIn(PROFILE["privacy_password"], str(caught.exception))

    @unittest.skipUnless(importlib.util.find_spec("pysnmp"), "requires SNMP dependencies")
    def test_live_poll_path_skips_pack_walk_and_optional_oids(self):
        from pysnmp.proto.rfc1902 import Integer, ObjectName, OctetString

        import apc

        values = {
            "comm": Integer(1),
            "model": OctetString("Fixture UPS"),
            "charge": Integer(91),
            "status": Integer(2),
            "runtime": Integer(48000),
        }
        for cfg in (PROFILE, {"version": 1, "community": "fixture"}):
            pairs = iter((ObjectName(apc.BASE + apc.OIDS[k]), v) for k, v in values.items())

            async def read(engine, auth, target, context, *oids, **kwargs):
                return None, 0, 0, [next(pairs) for _ in oids]

            with (
                self.subTest(version=cfg["version"]),
                patch("pysnmp.hlapi.v3arch.asyncio.get_cmd", read),
                patch("apc.enrich") as enrich,
                patch("history.record") as record,
            ):
                result = probe.test_connection(cfg)
                self.assertIn("Fixture UPS", result)
                self.assertIn("91% charge", result)
                self.assertIn("On utility", result)
                enrich.assert_not_called()
                record.assert_not_called()
