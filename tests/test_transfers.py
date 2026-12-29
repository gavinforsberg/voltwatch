"""Integration of short power transfers, telemetry and desktop imports."""

import runpy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import history
import monitor

ROOT = Path(__file__).resolve().parents[1]


class TransferTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db = self.folder / "history.sqlite3"
        history.initialize(self.db)
        self.state = monitor.State(False, {}, {}, self.db)
        self.status = history.StatusRecorder(self.db)

    def test_two_transfers_between_utility_readings(self):
        for t in (60, 120):
            history.record(self.db, dict(t=t, status="On utility"))
        for t, mode in enumerate(
            ("Eco mode", "On battery", "Trimming", "On battery", "On battery", "Boosting"),
            start=70,
        ):
            self.status(t, mode)
        points, events, count = history.chart(self.db, 0)
        self.assertEqual((count, len(points)), (2, 2))
        self.assertEqual(
            [(e["t"], e["detail"]) for e in events if e["name"] == "Power source"],
            [
                (75, "Utility restored"),
                (73, "On battery"),
                (72, "Utility restored"),
                (71, "On battery"),
            ],
        )
        self.assertEqual({e["source"] for e in events}, {"status"})
        later, first = history.outages(self.db, 0, 120)
        self.assertEqual((later["start"], later["restored"]), (73, 75))
        self.assertEqual((first["start"], first["restored"]), (71, 72))
        for row in (later, first):
            self.assertTrue(row["observed_transfer"])
            self.assertEqual(row["source"], "status")
            self.assertIsNone(row["first_charge"])
        self.assertEqual(history.outages(self.db, 0, 120, include_transfers=False), [])

    def test_missing_utility_and_gaps(self):
        self.status(100, "On battery")
        (active,) = history.outages(self.db, 0, 100)
        self.assertFalse(active["observed_transfer"])
        self.assertEqual(active["outcome"], "On battery")
        (stale,) = history.outages(self.db, 0, 105)
        self.assertEqual(stale["outcome"], "Observation interrupted")
        self.status(110, "On utility")
        self.status(111, "On battery")
        self.status(112, "Unknown")
        self.status(113, "On utility")
        episodes = history.outages(self.db, 0, 113)
        self.assertEqual(len(episodes), 2)
        for item in episodes:
            self.assertEqual(item["outcome"], "Observation interrupted")
            self.assertIsNone(item["restored"])

    def test_import_retention_and_idempotence(self):
        now = 1000 + history.RETENTION
        pairs = [(999, 1000), (1000, 1002), (1000, 1002), (1004, 1004), (now, now + 1)]
        self.assertEqual(history.import_transfers(self.db, pairs, now), 1)
        self.assertEqual(history.import_transfers(self.db, pairs, now), 0)
        self.status(1010, "On battery")
        self.status(1011, "On utility")
        with patch("monitor.time.time", return_value=now):
            self.assertEqual(len(monitor.outage_history(self.state)["episodes"]), 2)
            self.state.cfg["vendor"] = "cyberpower"
            self.assertEqual(monitor.outage_history(self.state)["episodes"], [])
        history.record(self.db, dict(t=now + 12, status="On utility"))
        self.assertEqual(history.outages(self.db, 0, now + 12), [])

    def test_import_from_desktop_without_copying_other_log_text(self):
        from tkinter import filedialog, messagebox

        from powerchute_log import read_transfers

        file = self.folder / "EventLog.txt"
        file.write_text(
            "06/15/24 11:20:00 User Logged In sensitive-fixture\n"
            "06/15/24 11:20:10 On Battery\n"
            "06/15/24 11:20:12 No Longer On Battery\n",
            encoding="utf-8",
        )
        (interval,) = read_transfers(file)
        now = interval[1] + 60
        action = runpy.run_path(str(ROOT / "desktop.pyw"))["import_powerchute"]
        with (
            patch("monitor.load_state", return_value=self.state),
            patch("time.time", return_value=now),
            patch.object(filedialog, "askopenfilename", side_effect=["", str(file), str(file)]),
            patch.object(messagebox, "showinfo") as info,
            patch.object(messagebox, "showerror") as error,
        ):
            action(None)
            info.assert_not_called()
            action(None)
            self.assertIn("Imported 1 ", info.call_args.args[1])
            action(None)
            self.assertIn("No new", info.call_args.args[1])
            error.assert_not_called()
            (episode,) = monitor.outage_history(self.state)["episodes"]
            self.assertEqual(episode["source"], "powerchute")
            self.assertEqual(episode["restored"] - episode["start"], 2)
            points, events, count = history.chart(self.db, 0)
            self.assertEqual((points, count), ([], 0))
            self.assertEqual([e["detail"] for e in events], ["Utility restored", "On battery"])
            self.assertTrue(all(e["source"] == "powerchute" for e in events))
            self.assertNotIn(b"sensitive-fixture", self.db.read_bytes())

    def test_local_only(self):
        for demo, cfg, usb, expected in [
            (False, {}, False, True),
            (False, {"host": "LOCALHOST"}, False, True),
            (False, {"host": "192.0.2.1"}, False, False),
            (True, {}, False, False),
            (False, {}, True, False),
            (False, {"vendor": "cyberpower"}, False, False),
        ]:
            state = monitor.State(demo, cfg, {}, self.db, native_usb=usb)
            self.assertEqual(state.local_apc, expected)
            self.assertEqual(bool(monitor.dashboard(state, 1)["status_check"]), expected)

    def test_watcher_starts_once_after_first_successful_poll(self):
        class Stop(BaseException):
            pass

        rows = [
            ConnectionError("No response"),
            dict(t=60, status="On utility"),
            dict(t=120, status="On utility"),
        ]
        with (
            patch("monitor.poll", side_effect=rows),
            patch("monitor.time.sleep", side_effect=[None, None, Stop]),
            patch("monitor.threading.Thread") as thread,
            self.assertRaises(Stop),
        ):
            monitor.collect(self.state)
        thread.assert_called_once()
        thread.return_value.start.assert_called_once()
        self.assertIs(thread.call_args.kwargs["target"], monitor.apc_watch.run)
        cfg, status = thread.call_args.kwargs["args"]
        self.assertIs(cfg, self.state.cfg)
        status(61, "On battery")
        status(62, "On utility")
        with patch("monitor.time.time", return_value=63):
            self.assertEqual(monitor.dashboard(self.state, 1)["status_check"], "Active")
        with patch("monitor.time.time", return_value=66):
            self.assertEqual(monitor.dashboard(self.state, 1)["status_check"], "Interrupted")
        (episode,) = history.outages(self.db, 0, 120)
        self.assertTrue(episode["observed_transfer"])
