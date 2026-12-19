"""Exercise the desktop lifecycle without changing real Windows startup settings."""

import runpy
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]


class DesktopTests(unittest.TestCase):
    def test_missing_tray_does_not_block_recording_at_sign_in(self):
        import tkinter as tk
        from tkinter import messagebox

        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        show = runpy.run_path(str(ROOT / "desktop.pyw"))["show_window"]
        tray, collector = Mock(), Mock()
        tray.Tray.side_effect = OSError("Explorer not ready")
        tray.starts_at_login.return_value = True
        with (
            patch.dict(show.__globals__, windows_tray=tray, collector=collector),
            patch.object(tk, "Tk", return_value=root),
            patch.object(messagebox, "showwarning") as dialog,
        ):
            root.after(200, root.destroy)
            show(start_hidden=True)
        dialog.assert_not_called()
        collector.assert_called_once()

    def test_mac_close_reopen_and_quit(self):
        root = Mock()
        restore = Mock()
        setup = runpy.run_path(str(ROOT / "desktop.pyw"))["mac_window"]
        setup(root, restore)
        root.protocol.assert_called_once_with("WM_DELETE_WINDOW", root.withdraw)
        commands = dict(c.args for c in root.createcommand.call_args_list)
        commands["::tk::mac::ReopenApplication"]()
        restore.assert_called_once()
        commands["::tk::mac::Quit"]()
        root.destroy.assert_called_once()

    def test_close_restore_exit(self):
        import tkinter as tk

        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        show = runpy.run_path(str(ROOT / "desktop.pyw"))["show_window"]
        tray = Mock()
        tray.starts_at_login.return_value = False
        running = threading.Event()
        observations = []

        def collector(stop, updates):
            running.set()
            stop.wait()
            running.clear()

        def inspect():
            observations.append((root.state(), running.is_set()))

        def close():
            root.tk.call(root.protocol("WM_DELETE_WINDOW"))
            inspect()
            tray.Tray.call_args.args[0].put("show")

        def exit_app():
            inspect()
            tray.Tray.call_args.args[0].put("exit")

        with (
            patch.dict(show.__globals__, windows_tray=tray, collector=collector),
            patch.object(tk, "Tk", return_value=root),
        ):
            root.after(100, inspect)
            root.after(150, lambda: tray.Tray.call_args.args[0].put("show"))
            root.after(600, inspect)
            root.after(650, close)
            root.after(1100, exit_app)
            timeout = root.after(3500, root.destroy)
            root.bind(
                "<Destroy>",
                lambda event: root.after_cancel(timeout) if event.widget is root else None,
                add="+",
            )
            show(start_hidden=True)
        self.assertEqual(
            observations,
            [("withdrawn", True), ("normal", True), ("withdrawn", True), ("normal", True)],
        )
        self.assertFalse(running.is_set())
        tray.Tray.return_value.close.assert_called_once()
        tray.set_login.assert_not_called()
