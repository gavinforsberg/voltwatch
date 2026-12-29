"""SQLite history, sampled chart points and transition events."""

import json
import math
import sqlite3
from contextlib import closing

from outages import UTILITY, merge, summarize

RETENTION = 90 * 86400
STATUS_GAP = 2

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
        # Keep short switches separate from the one-minute telemetry and CSV.
        con.execute("""CREATE TABLE IF NOT EXISTS transfers(
            source TEXT NOT NULL, start INTEGER NOT NULL, last INTEGER NOT NULL,
            restored INTEGER, observed INTEGER NOT NULL, interrupted INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY(start, source))""")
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
        cutoff = t - RETENTION
        con.execute("DELETE FROM transfers WHERE start<?", (cutoff,))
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


def import_transfers(db, pairs: list[tuple[int, int]], now: int) -> int:
    """Save only completed PowerChute intervals within the active history window."""
    cutoff = now - RETENTION
    with closing(sqlite3.connect(db)) as con, con:
        con.execute("DELETE FROM transfers WHERE start<?", (cutoff,))
        cursor = con.executemany(
            """INSERT INTO transfers(source,start,last,restored,observed)
               VALUES('powerchute',?,?,?,1) ON CONFLICT(start,source) DO NOTHING""",
            ((start, end, end) for start, end in pairs if cutoff <= start < end <= now),
        )
        return cursor.rowcount


class StatusRecorder:
    """Track one local APC session. Steady utility power causes no database writes."""

    def __init__(self, db):
        self.db = db
        self.previous = None
        self.utility = False
        self.start = None

    def __call__(self, t: int, status: str) -> None:
        continuous = self.previous is not None and 0 <= t - self.previous <= STATUS_GAP
        on_battery = status == "On battery"
        utility = status in UTILITY
        start = self.start
        if start is not None or on_battery:
            with closing(sqlite3.connect(self.db)) as con, con:
                if start is not None and (not continuous or not on_battery):
                    restored = t if continuous and utility else None
                    con.execute(
                        """UPDATE transfers SET restored=?, interrupted=?
                           WHERE source='status' AND start=?""",
                        (restored, restored is None, start),
                    )
                    start = None
                if on_battery:
                    if start is None:
                        start = t
                        con.execute(
                            """INSERT OR REPLACE INTO transfers(source,start,last,observed)
                               VALUES('status',?,?,?)""",
                            (t, t, continuous and self.utility),
                        )
                    else:
                        con.execute(
                            "UPDATE transfers SET last=? WHERE source='status' AND start=?",
                            (t, start),
                        )
        self.start, self.previous, self.utility = start, t, utility


def _transfer_episodes(con, since, now):
    watched, logged = [], []
    for source, start, last, restored, observed, interrupted in con.execute(
        """SELECT source,start,last,restored,observed,interrupted FROM transfers
           WHERE start BETWEEN ? AND ? ORDER BY start""",
        (since, now),
    ):
        if restored is not None:
            outcome = "Utility restored"
        elif interrupted or now - last > STATUS_GAP:
            outcome = "Observation interrupted"
        else:
            outcome = "On battery"
        target = logged if source == "powerchute" else watched
        target.append(
            dict(
                source=source,
                start=start,
                last=last,
                restored=restored,
                outcome=outcome,
                observed_transfer=bool(observed),
                samples=0,
                initial_runtime=None,
                first_charge=None,
                last_charge=None,
                average_load=None,
            )
        )
    return watched, logged


def outages(db, since, now, *, include_transfers=True):
    with closing(sqlite3.connect(db)) as con, con:
        con.execute("BEGIN")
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
        episodes = summarize((json.loads(data) for (data,) in result), now)
        if not include_transfers:
            return episodes
        return merge(episodes, *_transfer_episodes(con, since, now))
