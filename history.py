"""SQLite history, sampled chart points and transition events."""

import json
import math
import sqlite3
from contextlib import closing

from outages import summarize

FIELDS = {
    "status": "Power source",
    "test": "Self-test",
    "replace": "Replacement indicator",
    "battery": "Battery status",
    "runtime_test": "Runtime estimation test",
    "runtime_test_date": "Runtime estimation date",
    "replaced": "Recorded replacement date",
}


def chart_step(count: int) -> int:
    return max(1, math.ceil(count / 600))


def changes(previous, row):
    return [
        (row["t"], label, str(row[key]))
        for key, label in FIELDS.items()
        if key in previous and key in row and previous[key] != row[key]
    ]


def initialize(db):
    with closing(sqlite3.connect(db)) as con, con:
        con.execute("BEGIN IMMEDIATE")
        con.execute("CREATE TABLE IF NOT EXISTS samples(t INTEGER PRIMARY KEY,data TEXT NOT NULL)")
        # Index only the on-battery readings. Keep the original full-resolution data for CSV.
        con.execute("""CREATE INDEX IF NOT EXISTS battery_times ON samples(t)
                       WHERE json_extract(data,'$.status')='On battery'""")
        if not con.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='events'"
        ).fetchone():
            con.execute(
                "CREATE TABLE events(t INTEGER, name TEXT, detail TEXT, PRIMARY KEY(t,name))"
            )
            previous = {}
            for (data,) in con.execute("SELECT data FROM samples ORDER BY t"):
                row = json.loads(data)
                con.executemany("INSERT INTO events VALUES(?,?,?)", changes(previous, row))
                previous = row


def record(db, row):
    t = row["t"]
    with closing(sqlite3.connect(db)) as con, con:
        con.execute("BEGIN IMMEDIATE")
        previous = con.execute(
            "SELECT data FROM samples WHERE t<? ORDER BY t DESC LIMIT 1", (t,)
        ).fetchone()
        following = con.execute(
            "SELECT data FROM samples WHERE t>? ORDER BY t LIMIT 1", (t,)
        ).fetchone()
        con.execute("INSERT OR REPLACE INTO samples VALUES (?,?)", (t, json.dumps(row)))
        before = json.loads(previous[0]) if previous else {}
        for current in [row] + ([json.loads(following[0])] if following else []):
            con.execute("DELETE FROM events WHERE t=?", (current["t"],))
            con.executemany("INSERT INTO events VALUES(?,?,?)", changes(before, current))
            before = current
        cutoff = t - 90 * 86400
        con.execute("DELETE FROM events WHERE t<?", (cutoff,))
        con.execute("DELETE FROM samples WHERE t<?", (cutoff,))


def chart(db, since):
    with closing(sqlite3.connect(db)) as con, con:
        con.execute("BEGIN")
        count, first, last = con.execute(
            "SELECT count(*),min(t),max(t) FROM samples WHERE t>=?", (since,)
        ).fetchone()
        step = chart_step(count)
        points = [
            json.loads(data)
            for (data,) in con.execute(
                """
            WITH ranked AS (SELECT t,row_number() OVER (ORDER BY t)-1 AS i FROM samples WHERE t>=?)
            SELECT data FROM samples JOIN ranked USING(t) WHERE i % ? = 0 OR t=? ORDER BY t
        """,
                (since, step, last),
            )
        ]
        events = [
            dict(t=t, name=name, detail=detail)
            for t, name, detail in con.execute(
                "SELECT t,name,detail FROM events WHERE t>? AND t<=? ORDER BY t DESC,rowid DESC",
                (first, last),
            )
        ]
        return points, events, count


def outages(db, since, now):
    with closing(sqlite3.connect(db)) as con, con:
        result = con.execute(
            """
            WITH battery AS (SELECT t FROM samples WHERE t>=? AND json_extract(data,'$.status')='On battery'),
            neighbors AS (SELECT t FROM battery UNION SELECT (SELECT max(s.t) FROM samples s
                WHERE s.t<b.t AND s.t>=?) FROM battery b UNION SELECT (SELECT min(s.t) FROM samples s
                WHERE s.t>b.t) FROM battery b)
            SELECT data FROM samples WHERE t IN (SELECT t FROM neighbors) ORDER BY t
        """,
            (since, since),
        )
        return summarize((json.loads(data) for (data,) in result), now)
