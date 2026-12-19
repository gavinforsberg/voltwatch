"""Exercise the bundled desktop entry point using an isolated Windows profile."""

import os
import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import monitor
import settings

ROOT = Path(__file__).resolve().parents[1]


class WindowsRuntimeTests(unittest.TestCase):
    def setUp(self):
        local = Path(self.enterContext(tempfile.TemporaryDirectory())) / "Local AppData"
        self.folder = local / "Voltwatch"
        self.config = self.folder / "connection.toml"
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=str(local)))
        self.enterContext(patch.object(sys, "platform", "win32"))
        self.enterContext(patch.object(sys, "frozen", True, create=True))
        self.desktop = runpy.run_path(str(ROOT / "desktop.pyw"))

    def test_first_launch_and_upgrade(self):
        self.assertEqual(settings.data_directory(), self.folder)
        self.assertEqual(settings.default_config(), self.config)
        self.assertEqual(self.desktop["THEME_FILE"], self.folder / "theme")
        settings.prepare_windows_data()
        self.assertTrue(monitor.load_state(None, False, None).demo)
        self.assertFalse(self.config.exists())
        for name in ("connection.example.toml", "connection.cyberpower.example.toml"):
            self.assertEqual((self.folder / name).read_bytes(), (ROOT / name).read_bytes())

        # Neither private files nor user changes to an example should be overwritten.
        self.config.write_text('[snmp]\nversion=1\ncommunity="fixture"')
        example = self.folder / "connection.example.toml"
        example.write_text("edited")
        db = self.folder / "history.sqlite3"
        db.write_bytes(b"existing history")
        settings.prepare_windows_data()
        state = monitor.load_state(None, False, None)
        self.assertFalse(state.demo)
        self.assertEqual(state.db, db)
        self.assertEqual(db.read_bytes(), b"existing history")
        self.assertEqual(example.read_text(), "edited")

    def test_windowed_monitor_bypasses_tray_and_logs_without_a_console(self):
        main = self.desktop["main"]
        command = self.desktop["monitor_command"]()
        self.assertEqual(command, [sys.executable, "--monitor"])
        tray, show = Mock(), Mock()
        with (
            patch.dict(main.__globals__, windows_tray=tray, show_window=show),
            patch.object(sys, "argv", [*command, "--demo", "--port", "18765"]),
            patch.object(sys, "stdout", None),
            patch.object(sys, "stderr", None),
            patch.object(monitor, "ThreadingHTTPServer") as server,
        ):
            main()
        tray.activate_existing.assert_not_called()
        show.assert_not_called()
        server.assert_called_once_with(("127.0.0.1", 18765), monitor.Handler)
        self.assertTrue(server.return_value.state.demo)
        server.return_value.serve_forever.assert_called_once()
        log = (self.folder / "desktop-startup.log").read_text(encoding="utf-8")
        self.assertIn("127.0.0.1:18765 (demo)", log)

    def test_invalid_profile_leaves_a_diagnostic(self):
        self.folder.mkdir(parents=True)
        self.config.write_text('[snmp]\nauth_password="fixture-password"')
        with (
            patch.object(sys, "argv", self.desktop["monitor_command"]()),
            self.assertRaises(SystemExit),
        ):
            self.desktop["main"]()
        log = (self.folder / "desktop-startup.log").read_text(encoding="utf-8")
        self.assertIn("Set snmp.user", log)
        self.assertNotIn("fixture-password", log)

    def test_source_mode_keeps_the_existing_profile_and_interpreter(self):
        with patch.object(sys, "frozen", False):
            self.assertEqual(settings.default_config(), ROOT / "connection.toml")
            self.assertEqual(
                self.desktop["monitor_command"](), [sys.executable, str(ROOT / "monitor.py")]
            )
