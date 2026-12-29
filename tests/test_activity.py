"""UPS activity from legacy data, telemetry, local status and sanitized imports."""

import json
import sqlite3
import tempfile
import threading
import time
import unittest
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

import activity
import history
import monitor
from powerchute_log import PowerChuteLog, read_log


class ActivityTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db = self.folder / "history.sqlite3"
        history.initialize(self.db)

    def events(self, start=0, now=1000, vendor="apc"):
        return history.event_log(self.db, start, now, vendor)

    def export(self, *messages):
        path = self.folder / "EventLog.txt"
        path.write_text(
            "\n".join(f"04/03/24 10:10:{second:02} {msg}" for second, msg in messages),
            encoding="utf-8",
        )
        return read_log(path)

    def test_full_export_only_saves_known_activity(self):
        log = self.export(
            (20, "No Longer On Battery"),
            (19, "On Battery"),
            (19, "On Line (Green Mode) - Exited"),
            (12, "Communication Established"),
            (11, "Communication Lost"),
            (10, "Self Test Passed"),
            (9, "Self Test Initiated"),
            (8, "AVR Trim No Longer Active"),
            (7, "AVR Trim Active"),
            (6, "AVR Boost No Longer Active"),
            (5, "AVR Boost Active"),
            (4, "AVR Boost Active private-account"),
            (3, "User Logged In private-account"),
            (2, "SNMPV3: private-account"),
            (1, "Monitoring Started"),
        )
        self.assertEqual(len(log.transfers), 1)
        now = log.transfers[0][1]
        self.assertEqual(history.import_powerchute(self.db, log, now), (1, 12))
        self.assertEqual(history.import_powerchute(self.db, log, now), (0, 0))
        rows = self.events(now=now)
        self.assertEqual(len(rows), 12)
        self.assertTrue(all(e["source"] == "powerchute" for e in rows))
        self.assertEqual([e["t"] for e in rows], sorted([e["t"] for e in rows], reverse=True))
        self.assertEqual({e["detail"] for e in rows if e["t"] == now - 1}, {"Exited", "On battery"})
        self.assertEqual(
            [e["detail"] for e in rows if e["name"] == "Communication"], ["Restored", "Lost"]
        )
        self.assertNotIn(b"private-account", self.db.read_bytes())
        self.assertEqual(self.events(now=now, vendor="cyberpower"), [])
        self.assertEqual(self.events(now=now, vendor="macos"), [])

    def test_incomplete_entries_do_not_manufacture_outages(self):
        log = self.export(
            (1, "On Battery"),
            (2, "Monitoring Stopped"),
            (3, "No Longer On Battery"),
            (4, "Battery Disconnected"),
            (5, "Battery Reconnected"),
            (6, "Battery Needs Replacing"),
            (7, "Self Test Failed"),
            (8, "Low Battery"),
        )
        now = log.events[-1][0]
        self.assertEqual(history.import_powerchute(self.db, log, now), (0, 8))
        self.assertEqual(history.outages(self.db, 0, now), [])
        self.assertEqual(self.events(now=now)[0]["detail"], "Low battery")
        self.assertIn("Replace battery", [e["detail"] for e in self.events(now=now)])

    def test_voltage_green_and_test_states_are_not_outages(self):
        watch = history.StatusRecorder(self.db)
        for t, value in enumerate(
            (
                "On utility",
                "Boosting",
                "Boosting",
                "Trimming",
                "Eco mode",
                "Self-test",
                "On utility",
                "Battery test",
                "On utility",
            ),
            start=1,
        ):
            watch(t, value)
        rows = self.events()
        self.assertEqual(
            {(e["name"], e["detail"]) for e in rows if e["name"].startswith("AVR ")},
            {
                (f"AVR {mode}", state)
                for mode in ("trim", "boost")
                for state in ("Active", "No longer active")
            },
        )
        self.assertEqual(
            [e["detail"] for e in rows if e["name"] == "Green mode"], ["Exited", "Entered"]
        )
        self.assertEqual(
            [e["name"] for e in rows if e["category"] == "Tests"], ["Battery test", "Self-test"]
        )
        self.assertEqual(history.outages(self.db, 0, 30), [])
        self.assertEqual(len(self.events(2, 2)), 1)
        watch(10, "Boosting")
        watch(99, "On utility")
        self.assertFalse(any(e["detail"] == "No longer active" for e in self.events(10)))

    def test_same_result_new_test_and_battery_warnings(self):
        row = dict(test="Passed", test_date="2024-01-05", battery=2, replace=1)
        for t, change in enumerate(
            (
                {},
                {"test_date": "01/05/2024"},
                {"test_date": "01/12/2024", "battery": 3},
                {"test": "In progress", "battery": 4},
                {"test": "Failed", "replace": 2},
                {"replace": 1, "battery": 2},
                {},
            )
        ):
            row.update(change)
            history.record(self.db, dict(row, t=t * 60))
        events = self.events()
        for name, expected in (
            ("Self-test", ["Failed", "Started", "Passed"]),
            ("Battery status", ["Normal", "Fault", "Low battery"]),
            ("Replacement indicator", ["Cleared", "Replace battery"]),
        ):
            self.assertEqual([e["detail"] for e in events if e["name"] == name], expected)
        self.assertTrue(all(e["source"] == "telemetry" for e in events))
        self.assertEqual(self.events(0, 60), [])

    def test_communication_changes_once_per_failure_and_recovery(self):
        state = monitor.State(False, {"vendor": "cyberpower"}, {}, self.db)
        failure = ConnectionError("private-value")
        polls = [
            dict(t=10, status="On utility"),
            failure,
            failure,
            dict(t=190, status="On utility"),
            dict(t=250, status="On utility"),
        ]
        with (
            patch.object(monitor, "poll", side_effect=polls),
            patch.object(monitor.time, "time", return_value=70),
            patch.object(monitor.time, "sleep", side_effect=[None] * 4 + [StopIteration]),
            self.assertRaises(StopIteration),
        ):
            monitor.collect(state)
        events = self.events(vendor="cyberpower")
        self.assertEqual([e["detail"] for e in events], ["Restored", "Lost", "Established"])
        self.assertEqual(events[1]["t"], 70)
        self.assertNotIn(b"private-value", self.db.read_bytes())
        self.assertEqual(self.events(), [])

    def test_three_sources_reconcile_without_losing_nearby_switches(self):
        for t, status in [(0, "On utility"), (60, "On battery"), (120, "On utility")]:
            history.record(self.db, dict(t=t, status=status))
        watch = history.StatusRecorder(self.db)
        for t, mode in enumerate(
            (
                "On utility",
                "On battery",
                "On battery",
                "On utility",
                "On utility",
                "On battery",
                "On utility",
            ),
            start=59,
        ):
            watch(t, mode)
        self.assertEqual(history.import_transfers(self.db, [(59, 61), (63, 64)], 130), 2)
        rows = self.events()
        self.assertEqual([e["t"] for e in rows], [64, 63, 61, 59])
        self.assertTrue(all(e["source"] == "powerchute" for e in rows))
        self.assertEqual([e["t"] for e in self.events(62)], [64, 63])
        self.assertEqual(len(history.outages(self.db, 0, 130)), 2)
        history.record(self.db, dict(t=60, status="On utility"))
        self.assertEqual(self.events(), rows)

    def test_another_dip_after_recorded_return_is_not_a_duplicate(self):
        history.import_transfers(self.db, [(10, 11)], 200)
        history.record(self.db, dict(t=40, status="On battery"))
        history.record(self.db, dict(t=100, status="On utility"))
        self.assertEqual([e["t"] for e in self.events()], [100, 40, 11, 10])

    def test_overlapping_exports_use_one_recovery(self):
        partial = self.export((4, "Communication Established"))
        full = self.export((3, "Communication Lost"), (4, "Communication Established"))
        now = partial.events[0][0]
        self.assertEqual(history.import_powerchute(self.db, partial, now), (0, 1))
        self.assertEqual(history.import_powerchute(self.db, full, now), (0, 1))
        self.assertEqual([e["detail"] for e in self.events(now=now)], ["Restored", "Lost"])

    def test_retention_and_import_boundaries(self):
        now = history.RETENTION + 100
        log = PowerChuteLog(
            [], [(99, "started"), (100, "stopped"), (now, "green_on"), (now + 1, "green_off")]
        )
        self.assertEqual(history.import_powerchute(self.db, log, now), (0, 2))
        self.assertEqual([e["t"] for e in self.events(0, now)], [now, 100])
        history.record(self.db, dict(t=now + 1, status="On utility"))
        self.assertEqual([e["t"] for e in self.events(0, now + 1)], [now])

    def test_existing_samples_and_stored_transfers_are_backfilled_once(self):
        db = self.folder / "legacy.sqlite3"
        with closing(sqlite3.connect(db)) as con, con:
            con.executescript("""
              CREATE TABLE samples(t INTEGER PRIMARY KEY, data TEXT NOT NULL);
              CREATE TABLE events(t INTEGER,name TEXT,detail TEXT,PRIMARY KEY(t,name));
              INSERT INTO events VALUES(240,'Battery status','3');
              CREATE TABLE transfers(source TEXT,start INTEGER,last INTEGER,restored INTEGER,
                  observed INTEGER,interrupted INTEGER,PRIMARY KEY(start,source));
              INSERT INTO transfers VALUES('status',160,160,161,1,0);
              INSERT INTO transfers VALUES('powerchute',120,122,122,1,0);
            """)
            for t, battery in ((180, 2), (240, 3)):
                con.execute(
                    "INSERT INTO samples VALUES(?,?)", (t, json.dumps(dict(t=t, battery=battery)))
                )
        history.initialize(db)
        history.initialize(db)
        rows = history.event_log(db, 0, 300)
        self.assertEqual(
            [(e["t"], e["detail"]) for e in rows],
            [
                (240, "Low battery"),
                (161, "Utility restored"),
                (160, "On battery"),
                (122, "Utility restored"),
                (120, "On battery"),
            ],
        )
        self.assertEqual(len(history.outages(db, 0, 300)), 2)
        self.assertEqual(history.chart(db, 0)[2], 2)

    def test_http_history_works_without_samples_and_demo_is_isolated(self):
        now = int(time.time())
        history.signal(self.db, now - 200, "apc", "lost")
        history.signal(self.db, now - 60 * 86400, "apc", "connected")
        with monitor.ThreadingHTTPServer(("127.0.0.1", 0), monitor.Handler) as server:
            server.state = monitor.State(False, {}, {}, self.db)

            def get(path):
                worker = threading.Thread(target=server.handle_request)
                worker.start()
                with closing(HTTPConnection("127.0.0.1", server.server_port, timeout=4)) as client:
                    client.request("GET", path)
                    with client.getresponse() as response:
                        self.assertEqual(response.status, 200)
                        result = json.load(response)
                worker.join()
                return result["events"]

            self.assertEqual(len(get("/api?hours=24")), 1)
            self.assertEqual(len(get("/api/events?hours=24")), 1)
            self.assertEqual(len(get("/api/events?hours=2160")), 2)
            server.state.demo = True
            demo = get("/api/events?hours=168")
            self.assertTrue(demo)
            self.assertTrue(all(e["source"] == "demo" for e in demo))

    def test_known_codes_have_display_metadata(self):
        from powerchute_log import _MESSAGES

        self.assertTrue(set(_MESSAGES.values()) <= activity.EVENTS.keys())
