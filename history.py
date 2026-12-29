"""SQLite history, sampled chart points and transition events."""

import json
import math
import sqlite3
import time
from contextlib import closing

import activity
from outages import UTILITY, merge, summarize
from powerchute_log import PowerChuteLog

RETENTION = 90 * 86400
STATUS_GAP = 2

_SIGNAL = "INSERT OR IGNORE INTO signals(t,vendor,source,code) VALUES(?,?,?,?)"


def chart_step(count: int) -> int:
    return max(1, math.ceil(count / 600))


def changes(previous, row):
    return [(row["t"], code, value) for code, value in activity.readings(previous, row)]


def _initialize_events(con):
    # Minute observations can be corrected when a sample is re-read. Keep
    # independent observations in a separate table so corrections leave them intact.
    if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='signals'").fetchone():
        return
    con.execute("""CREATE TABLE signals(
        t INTEGER NOT NULL, vendor TEXT NOT NULL, source TEXT NOT NULL, code TEXT NOT NULL,
        PRIMARY KEY(t,vendor,source,code))""")
    # Materialize both sides of previously recorded v1.3.1 transfers on upgrade.
    con.execute("""INSERT INTO signals SELECT start,'apc',source,'battery_on' FROM transfers""")
    con.execute("""INSERT OR IGNORE INTO signals
        SELECT restored,'apc',source,'restored' FROM transfers WHERE restored IS NOT NULL""")
    # Rebuild the derived minute index once from the original readings, retaining
    # the existing three-column schema. A failed upgrade rolls back atomically.
    con.execute(
        "CREATE TABLE IF NOT EXISTS events(t INTEGER,name TEXT,detail TEXT,PRIMARY KEY(t,name))"
    )
    con.execute("DELETE FROM events")
    previous = {}
    for (data,) in con.execute("SELECT data FROM samples ORDER BY t"):
        row = json.loads(data)
        con.executemany("INSERT OR IGNORE INTO events VALUES(?,?,?)", changes(previous, row))
        previous = row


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
        _initialize_events(con)


def signal(db, t: int, vendor: str, code: str, source: str = "monitor"):
    """Record a collector or watcher transition, without diagnostic text."""
    with closing(sqlite3.connect(db)) as con, con:
        con.execute(_SIGNAL, (t, vendor, source, code))
        con.execute("DELETE FROM signals WHERE t<?", (t - RETENTION,))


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
            con.executemany("INSERT OR IGNORE INTO events VALUES(?,?,?)", changes(before, current))
            before = current
        cutoff = t - RETENTION
        con.execute("DELETE FROM transfers WHERE start<?", (cutoff,))
        con.execute("DELETE FROM events WHERE t<?", (cutoff,))
        con.execute("DELETE FROM signals WHERE t<?", (cutoff,))
        con.execute("DELETE FROM samples WHERE t<?", (cutoff,))


def _events(con, since: int, now: int, vendor: str):
    # Event timestamps may be before the first sample or after the latest one.
    # Include a short lookback for matching a delayed reading across a range boundary.
    cutoff = since - activity.SAMPLE_LAG
    rows = con.execute(
        """SELECT t,'telemetry',name,detail FROM events WHERE t BETWEEN ? AND ?
           UNION ALL
           SELECT t,source,code,'' FROM signals WHERE vendor=? AND t BETWEEN ? AND ?
           ORDER BY t""",
        (cutoff, now, vendor, cutoff, now),
    )
    return activity.timeline((activity.Event(*row) for row in rows), since, now)


def event_log(db, since: int, now: int, vendor: str = "apc"):
    with closing(sqlite3.connect(db)) as con:
        return _events(con, since, now, vendor)


def chart(db, since, *, vendor="apc", now=None):
    with closing(sqlite3.connect(db)) as con, con:
        con.execute("BEGIN")
        count, last = con.execute(
            "SELECT count(*),max(t) FROM samples WHERE t>=?", (since,)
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
        events = _events(con, since, int(time.time()) if now is None else now, vendor)
        return points, events, count


def import_powerchute(db, log: PowerChuteLog, now: int) -> tuple[int, int]:
    """Commit the transfer pairs and recognized events together, even without samples."""
    cutoff = now - RETENTION
    with closing(sqlite3.connect(db)) as con, con:
        con.execute("DELETE FROM transfers WHERE start<?", (cutoff,))
        con.execute("DELETE FROM signals WHERE t<?", (cutoff,))
        transfers = con.executemany(
            """INSERT INTO transfers(source,start,last,restored,observed)
               VALUES('powerchute',?,?,?,1) ON CONFLICT(start,source) DO NOTHING""",
            ((start, end, end) for start, end in log.transfers if cutoff <= start < end <= now),
        )
        events = con.executemany(
            _SIGNAL,
            (
                (t, "apc", "powerchute", code)
                for t, code in log.events
                if cutoff <= t <= now and code in activity.EVENTS
            ),
        )
        return transfers.rowcount, events.rowcount


def import_transfers(db, pairs: list[tuple[int, int]], now: int) -> int:
    """Import an already paired, transfer-only export."""
    valid = [(start, end) for start, end in pairs if now - RETENTION <= start < end <= now]
    events = [edge for a, b in valid for edge in ((a, "battery_on"), (b, "restored"))]
    return import_powerchute(db, PowerChuteLog(valid, events), now)[0]


class StatusRecorder:
    """Track one local APC session. Steady utility power causes no database writes."""

    def __init__(self, db):
        self.db = db
        self.previous = None
        self.status = None
        self.start = None

    def __call__(self, t: int, status: str, *, seed: bool = False) -> None:
        continuous = self.previous is not None and 0 <= t - self.previous <= STATUS_GAP
        on_battery = status == "On battery"
        utility = status in UTILITY
        start = self.start
        codes = activity.status_codes(self.status, status, continuous)
        if not continuous and on_battery and "battery_on" not in codes:
            codes.append("battery_on")
        if seed:
            # The first full reading is already represented by the minute index.
            codes = []
        if start is not None or on_battery or codes:
            with closing(sqlite3.connect(self.db)) as con, con:
                con.executemany(_SIGNAL, ((t, "apc", "status", code) for code in codes))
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
                            (t, t, continuous and self.status in UTILITY),
                        )
                    else:
                        con.execute(
                            "UPDATE transfers SET last=? WHERE source='status' AND start=?",
                            (t, start),
                        )
        self.start, self.previous, self.status = start, t, status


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
