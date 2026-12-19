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

        def verify_step():
            # Wait for Tk and the collector to acknowledge each action. The timer
            # below is only a deadline, independent of the speed of the runner.
            index = len(observations)
            state = root.state()
            if not running.is_set() or state != expected[index]:
                root.after(25, verify_step)
                return
            observations.append((state, running.is_set()))
            commands = tray.Tray.call_args.args[0]
            if index == 1:
                root.tk.call(root.protocol("WM_DELETE_WINDOW"))
            elif index == 3:
                commands.put("exit")
                return
            else:
                commands.put("show")
            root.after(25, verify_step)

        expected = ["withdrawn", "normal", "withdrawn", "normal"]
        timed_out = []

        def on_timeout():
            timed_out.append((root.state(), running.is_set()))
            root.destroy()

        with (
            patch.dict(show.__globals__, windows_tray=tray, collector=collector),
            patch.object(tk, "Tk", return_value=root),
        ):
            root.after(25, verify_step)
            timeout = root.after(8000, on_timeout)
            root.bind(
                "<Destroy>",
                lambda event: root.after_cancel(timeout) if event.widget is root else None,
                add="+",
            )
            show(start_hidden=True)
        self.assertFalse(timed_out, f"Desktop stalled after {observations}")
        self.assertEqual(observations, [(state, True) for state in expected])
        self.assertFalse(running.is_set())
        tray.Tray.return_value.close.assert_called_once()
        tray.set_login.assert_not_called()
