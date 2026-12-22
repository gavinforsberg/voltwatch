"""Validate desktop form behavior with isolated profiles and simulated devices."""

import tempfile
import threading
import time
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import connection_setup as setup
from connection_profile import read_profile


class SetupTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.addCleanup(self.root.destroy)
        self.root.update()
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.folder / "connection.toml"
        self.enterContext(patch.object(setup, "default_config", return_value=self.path))
        self.saved = Mock()
        self.probe = self.enterContext(
            patch.object(setup, "test_connection", return_value="Connected")
        )
        self.old = self.folder / "legacy.toml"
        self.old.write_text(
            '[snmp]\nvendor="cyberpower"\nuser="fixture"\nauth_password="sample-auth"\n'
            'privacy_password="sample-privacy"\n[battery]\ninterval_months=42\n'
        )

    def open(self, platform="win32"):
        with patch.object(setup.sys, "platform", platform):
            self.form = setup.ConnectionSetup(self.root, self.saved)
        self.root.update()
        return self.form

    def finish(self):
        deadline = time.monotonic() + 4
        while self.form.busy and time.monotonic() < deadline:
            self.root.update()
            time.sleep(0.01)
        self.assertFalse(self.form.busy)

    def test_import_review_test_save(self):
        form = self.open()
        self.assertEqual(form.fields["auth_protocol"].get(), "SHA256")
        self.assertNotIn("macOS USB", form.source_widget["values"])
        with patch.object(setup.filedialog, "askopenfilename", return_value=str(self.old)):
            form.import_button.invoke()
        self.assertEqual(form.fields["auth_protocol"].get(), "SHA1")
        self.assertEqual(form.source.get(), "CyberPower PowerPanel")
        self.assertTrue(form.rows["auth_password"][1].cget("show"))
        self.assertTrue(form.rows["privacy_password"][1].cget("show"))
        self.probe.assert_not_called()
        form.test_button.invoke()
        self.finish()
        self.assertFalse(self.path.exists())
        self.assertEqual(form.feedback.cget("text"), "Connected")
        form.save_button.invoke()
        self.probe.assert_called_once()
        self.saved.assert_called_once()
        settings = read_profile(self.path)
        self.assertEqual(settings["battery"], {"interval_months": 42})
        self.assertEqual(settings["snmp"]["privacy_password"], "sample-privacy")
        self.assertEqual(settings["snmp"]["port"], 161)
        self.assertEqual(settings["snmp"]["vendor"], "cyberpower")
        self.assertNotIn("port", read_profile(self.old)["snmp"])

    def test_edits_retest_and_failure_keeps_original(self):
        previous = self.old.read_bytes()
        self.path.write_bytes(previous)
        form = self.open()
        form.check()
        self.finish()
        form.fields["port"].set("6547")
        self.probe.side_effect = ConnectionError("No reply")
        form.save_button.invoke()
        self.finish()
        self.assertEqual(self.probe.call_count, 2)
        self.assertEqual(self.path.read_bytes(), previous)
        self.assertIn("No reply", form.feedback.cget("text"))
        self.saved.assert_not_called()

    def test_cancel_pending_save_and_reject_invalid_inputs(self):
        form = self.open()
        form.fields["port"].set("https://localhost:6547")
        form.save_button.invoke()
        self.probe.assert_not_called()
        self.assertIn("UDP port", form.feedback.cget("text"))
        form.fields["port"].set("161")
        form.fields["version"].set(setup.V1)
        form.fields["community"].set("fixture")
        pending = threading.Event()
        self.probe.side_effect = lambda config: pending.wait(3)
        try:
            form.save_button.invoke()
            self.assertTrue(form.busy)
            form.destroy()
        finally:
            pending.set()
        self.root.update()
        self.assertFalse(self.path.exists())
        self.saved.assert_not_called()

    def test_usb_switch_and_battery_preservation(self):
        self.path.write_bytes(self.old.read_bytes())
        form = self.open("darwin")
        form.source.set("macOS USB")
        form.change_source()
        self.root.update()
        self.assertFalse(form.form.winfo_ismapped())
        form.save_button.invoke()
        self.finish()
        self.probe.assert_called_once_with(None)
        self.assertEqual(read_profile(self.path), {"battery": {"interval_months": 42}})

    def test_concurrent_changes_are_never_overwritten(self):
        self.path.write_bytes(self.old.read_bytes())
        form = self.open()
        self.path.write_text("[battery]\ninterval_months=36")
        form.save_button.invoke()
        self.finish()
        self.saved.assert_not_called()
        self.assertIn("changed", form.feedback.cget("text"))
        self.assertEqual(read_profile(self.path), {"battery": {"interval_months": 36}})
