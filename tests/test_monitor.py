import csv
import io
import json
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from datetime import date
from http.client import HTTPConnection
from pathlib import Path

import battery_plan
import history
import monitor
from outages import summarize


class ScheduleTests(unittest.TestCase):
    def test_date_sources(self):
        row = {"model": "CP1000AVRLCDa", "replaced": "01/31/2024"}
        today = date(2026, 12, 12)
        for extra, settings, expected in [
            ({}, {}, "2027-07-31"),
            ({}, {"suggested_replacement": "2028-11-12"}, "2028-11-12"),
            ({}, {"suggested_replacement": "2023-12-31"}, "2027-07-31"),
            ({"device_due": "Dec 2026"}, {"suggested_replacement": "2028-11-12"}, "2026-12"),
            ({"replaced": "2029-12-01"}, {}, None),
            ({"replaced": "1969-12-31"}, {}, None),
            (
                {},
                {"original_install": "2024-01-31", "replacement_dates": ["2021-01-01"]},
                "2027-07-31",
            ),
        ]:
            with self.subTest(extra=extra, settings=settings):
                plan = battery_plan.assess(row | extra, settings, today, "cyberpower")
                self.assertEqual(plan["due"], expected)
                if expected == "2026-12":
                    self.assertEqual(plan["state"], "Due this month")
                    self.assertIsNone(plan["days"])

    def test_configuration(self):
        for cfg, key in [
            ({}, "user"),
            ({"user": "fixture"}, "auth_password"),
            ({"user": "fixture", "auth_password": "a" * 9}, "privacy_password"),
            ({"version": 1}, "community"),
            ({"port": 65536}, "port"),
        ]:
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, key):
                monitor.validate_snmp(cfg)
        monitor.validate_snmp({"version": "1", "community": "fixture"})


class HistoryTests(unittest.TestCase):
    def test_upgrade_retry_sampling_and_outages(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "history.sqlite3"
            rows = [{"t": i * 60, "serial": "a", "status": "On utility"} for i in range(1201)]
            for i in (10, 11, 12, 30, 31):
                rows[i]["status"] = "On battery"
            rows[12]["serial"] = "b"
            # Remove two minutes to interrupt the second outage.
            del rows[32:34]
            with closing(sqlite3.connect(db)) as con, con:
                con.execute("CREATE TABLE samples(t INTEGER PRIMARY KEY,data TEXT NOT NULL)")
                con.executemany(
                    "INSERT INTO samples VALUES(?,?)", ((r["t"], json.dumps(r)) for r in rows)
                )
            history.initialize(db)
            history.initialize(db)
            history.record(db, rows[-1])
            points, events, count = history.chart(db, 0)
            self.assertEqual(count, len(rows))
            self.assertLessEqual(len(points), 601)
            self.assertEqual(points[-1], rows[-1])
            self.assertEqual(len(events), 4)
            episodes = history.outages(db, 0, rows[-1]["t"])
            self.assertEqual(episodes, summarize(rows, rows[-1]["t"]))
            self.assertEqual([e["outcome"] for e in episodes], ["Observation interrupted"] * 3)
            correction = dict(rows[10], status="On utility")
            history.record(db, correction)
            self.assertNotIn(correction["t"], [e["t"] for e in history.chart(db, 0)[1]])


class ServerTests(unittest.TestCase):
    def test_demo_export(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "unused.sqlite3"
            with monitor.ThreadingHTTPServer(("127.0.0.1", 0), monitor.Handler) as server:
                server.state = monitor.State(True, {}, {}, db)
                for path in ("/api?hours=1", "/export.csv?hours=1"):
                    thread = threading.Thread(target=server.handle_request)
                    thread.start()
                    with closing(
                        HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                    ) as client:
                        client.request("GET", path)
                        with client.getresponse() as response:
                            body = response.read()
                    thread.join()
                    if path.startswith("/api"):
                        data = json.loads(body)
                        self.assertTrue(data["demo"])
                        self.assertEqual(data["count"], 61)
                    else:
                        reader = csv.DictReader(io.StringIO(body.decode()))
                        self.assertEqual(
                            reader.fieldnames,
                            ["t", *dict.fromkeys([*monitor.apc.OIDS, *monitor.cyberpower.OIDS])],
                        )
                        rows = list(reader)
                        self.assertEqual(len(rows), 61)
                        self.assertEqual(rows[0]["serial"], "DEMO-1000")
            self.assertFalse(db.exists())

    def test_live_api(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "history.sqlite3"
            history.initialize(db)
            with monitor.ThreadingHTTPServer(("127.0.0.1", 0), monitor.Handler) as server:
                server.state = monitor.State(False, {}, {}, db)
                thread = threading.Thread(target=server.serve_forever)
                thread.start()
                try:
                    for path, status in [
                        ("/api/health", 200),
                        ("/api", 200),
                        ("/export.csv", 200),
                        ("/api/outages", 200),
                        ("/voltwatch.zip", 404),
                    ]:
                        with self.subTest(path=path):
                            client = HTTPConnection("127.0.0.1", server.server_port)
                            client.request("GET", path)
                            resp = client.getresponse()
                            self.assertEqual(resp.status, status)
                            if path == "/api/health":
                                self.assertEqual(json.load(resp)["app"], "Voltwatch")
                            client.close()
                    client = HTTPConnection("127.0.0.1", server.server_port)
                    client.request("GET", "/api", headers={"Host": "external.invalid"})
                    self.assertEqual(client.getresponse().status, 403)
                    client.close()
                finally:
                    server.shutdown()
                    thread.join()


class EdgeCases(unittest.TestCase):
    def test_retention_boundary(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "history.sqlite3"
            history.initialize(db)
            for t, status in [
                (0, "On utility"),
                (60, "On battery"),
                (120, "On utility"),
                (120 + 90 * 86400, "On utility"),
            ]:
                history.record(db, {"t": t, "status": status})
            with closing(sqlite3.connect(db)) as con:
                self.assertEqual(con.execute("SELECT t FROM events").fetchall(), [(120,)])
                self.assertEqual(con.execute("SELECT min(t) FROM samples").fetchone(), (120,))
            db.unlink()

    def test_estimated_window(self):
        for model, expected in [
            ("Smart-UPS 1000", ["2022-03", "2024-03"]),
            ("Smart-UPS Lithium Ion", None),
            ("Smart-UPS SMTL1000", None),
        ]:
            with self.subTest(model=model):
                plan = battery_plan.assess(
                    {"model": model, "replaced": "2019-03-12"}, {}, date(2025, 1, 1), "apc"
                )
                self.assertEqual(plan["estimated_window"], expected)
                if expected:
                    self.assertEqual(plan["state"], "Past estimated window")

    def test_single_sample_and_shutdown(self):
        sample = {"serial": "A", "t": 100, "status": "On battery"}
        (active,) = summarize([sample], 250)
        self.assertEqual(active["outcome"], "On battery")
        self.assertFalse(active["observed_transfer"])
        self.assertIsNone(active["restored"])
        (interrupted,) = summarize([sample], 251)
        self.assertEqual(interrupted["outcome"], "Observation interrupted")
        newest, previous = summarize([sample, dict(sample, serial="B", t=160)], 160)
        self.assertEqual(previous["outcome"], "Observation interrupted")
        self.assertEqual(newest["samples"], 1)
