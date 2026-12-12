"""Voltwatch local UPS monitor. Run with Python 3.11 or newer."""

import argparse
import asyncio
import csv
import io
import json
import logging
import math
import sqlite3
import threading
import time
import tomllib
import webbrowser
from dataclasses import dataclass
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from logging.handlers import RotatingFileHandler
from pathlib import Path
from urllib.parse import urlsplit

import apc
import battery_plan
import cyberpower
import history
from outages import summarize
from settings import VERSION, dashboard_port

ROOT = Path(__file__).resolve().parent
TESTS = {1: "Passed", 2: "Failed", 3: "Invalid", 4: "In progress"}


def self_test_display(row: dict) -> str | None:
    result = row.get("test")
    if result in ("Passed", "Failed"):
        run_date = battery_plan.service_date(row.get("test_date"), date.today())
        if run_date:
            return f"{result} · {run_date:%Y-%m-%d}"
    return result


def sample_demo(t):
    phase = (t % 86400) / 86400
    outage = 0.55 < phase < 0.565
    load = round(32 + 3 * math.sin(t / 2800) + 1.7 * math.cos(t / 680), 1)
    return dict(
        t=t,
        model="Smart-UPS C 1000",
        serial="DEMO-1000",
        status="On battery" if outage else "On utility",
        charge=round(100 - 12 * min(1, (phase - 0.55) / 0.015), 1)
        if outage
        else round(88 + 12 * (phase - 0.565) / 0.03, 1)
        if 0.565 <= phase < 0.595
        else 100,
        input=0 if outage else round(120 + 1.1 * math.sin(t / 930), 1),
        output=120,
        load=load,
        runtime=round(43 - (load - 32) * 0.7, 1),
        battery_voltage=27,
        temperature=26,
        replace=1,
        battery=2,
        test="Passed",
        runtime_test="Successful",
        runtime_test_date="2026-01-15",
        device_due="2028-02-14",
        test_date=datetime.fromtimestamp(t - 86400).strftime("%Y-%m-%d"),
        replaced="2025-02-14",
    )


AGENTS = {"apc": "PowerChute", "cyberpower": "PowerPanel Business Local"}


async def poll(cfg: dict) -> dict:
    from pysnmp.hlapi.v3arch.asyncio import (
        CommunityData,
        ContextData,
        ObjectIdentity,
        ObjectType,
        SnmpEngine,
        UdpTransportTarget,
        UsmUserData,
        get_cmd,
        next_cmd,
        usmAesCfb128Protocol,
        usmHMAC192SHA256AuthProtocol,
        usmHMACSHAAuthProtocol,
    )

    vendor = cfg.get("vendor", "apc")
    profile = {"apc": apc, "cyberpower": cyberpower}[vendor]
    base, oids = profile.BASE, profile.OIDS
    auth_name = cfg.get("auth_protocol", profile.AUTH).upper()
    engine = SnmpEngine()
    try:
        host, port = cfg.get("host", "127.0.0.1"), int(cfg.get("port", 161))
        target = await UdpTransportTarget.create((host, port), timeout=3, retries=1)
        if str(cfg.get("version", "3")) == "3":
            auth = UsmUserData(
                cfg["user"],
                cfg["auth_password"],
                cfg["privacy_password"],
                authProtocol={
                    "SHA": usmHMACSHAAuthProtocol,
                    "SHA1": usmHMACSHAAuthProtocol,
                    "SHA256": usmHMAC192SHA256AuthProtocol,
                }[auth_name],
                privProtocol=usmAesCfb128Protocol,
            )
        else:
            auth = CommunityData(cfg["community"], mpModel=0)
        row = {"t": int(time.time())}

        async def read(key, oid):
            err, status, _, pairs = await get_cmd(
                engine,
                auth,
                target,
                ContextData(),
                ObjectType(ObjectIdentity(base + oid)),
                lookupMib=False,
            )
            optional = key in (
                "runtime_test",
                "runtime_test_date",
                "manufactured",
                "device_due",
                "service_months",
            )
            if err:
                if optional and type(err).__name__ == "RequestTimedOut" and row.get("model"):
                    return
                kind = type(err).__name__
                hints = {
                    "RequestTimedOut": "No reply. Check the UDP listener and its owning process. Some agents silently discard requests with mismatched credentials.",
                    "UnknownUserName": "Match the SNMPv3 username in connection.toml to the applied SNMP profile.",
                    "WrongDigest": f"Check {auth_name} and the authentication passphrase.",
                    "DecryptionError": "Check AES-128 and the privacy passphrase.",
                    "UnsupportedSecurityLevel": "Check that the profile enables both authentication and privacy.",
                }
                raise ConnectionError(
                    f"SNMP {kind} at {host}:{port} (UDP), reading {key}. "
                    + hints.get(kind, "Review the applied SNMP profile.")
                )

            if optional and status:
                return
            if status and int(status) != 2:
                raise ConnectionError(
                    f"SNMP agent at {host}:{port} returned {status.prettyPrint()} for {key}. Check Read access."
                )
            if status or not pairs:
                return
            store(key, pairs[0][1])

        def store(key, val):
            if val.__class__.__name__ in ("NoSuchObject", "NoSuchInstance", "EndOfMibView"):
                return
            if key in (
                "model",
                "serial",
                "test_date",
                "replaced",
                "runtime_test_date",
                "manufactured",
                "device_due",
            ):
                # PowerNet DisplayString values may include trailing NUL padding.
                row[key] = (
                    val.asOctets().decode("ascii", errors="replace").strip("\x00 ")
                    if hasattr(val, "asOctets")
                    else val.prettyPrint()
                )
            else:
                row[key] = int(val)

        fields = list(oids.items())
        batching = str(cfg.get("version", "3")) == "3"
        for offset in range(0, len(fields), 6):
            group = fields[offset : offset + 6]
            if batching:
                requests = [ObjectType(ObjectIdentity(base + oid)) for _, oid in group]
                err, status, _, pairs = await get_cmd(
                    engine, auth, target, ContextData(), *requests, lookupMib=False
                )
                if (
                    not err
                    and not status
                    and len(pairs) == len(group)
                    and all(str(name) == base + oid for (name, _), (_, oid) in zip(pairs, group))
                ):
                    for (key, _), (_, value) in zip(group, pairs):
                        store(key, value)
                    continue
                batching = False
            for key, oid in group:
                await read(key, oid)
        for key in (
            "charge",
            "runtime",
            "input",
            "output",
            "load",
            "temperature",
            "battery_voltage",
        ):
            if row.get(key) == -1:
                row.pop(key)
        if len(row) == 1:
            raise ConnectionError(
                f"No supported {vendor.upper()} readings were returned. Verify the selected vendor and SNMP agent."
            )
        profile.normalize(row)
        if hasattr(profile, "enrich"):

            async def get_next(cursor):
                return await next_cmd(
                    engine,
                    auth,
                    target,
                    ContextData(),
                    ObjectType(ObjectIdentity(cursor)),
                    lookupMib=False,
                )

            await profile.enrich(row, get_next)
        if "runtime" in row:
            row["runtime"] = round(row["runtime"] / 6000, 1)
        if "status" in row:
            row["status"] = profile.STATES.get(row["status"], "Unknown")
        if "runtime_test" in row:
            row["runtime_test"] = profile.RUNTIME_RESULTS.get(row["runtime_test"], "Unknown")
        if "test" in row:
            row["test"] = TESTS.get(row["test"], "Unknown")
        return row
    finally:
        engine.close_dispatcher()


@dataclass
class State:
    demo: bool
    cfg: dict
    planning: dict
    db: Path
    bundle: Path | None = None
    error: str = ""

    @property
    def vendor(self):
        return self.cfg.get("vendor", "apc")


def collect(state: State) -> None:
    deadline = time.monotonic()
    while True:
        try:
            history.record(state.db, asyncio.run(poll(state.cfg)))
            state.error = ""
        except (ConnectionError, ModuleNotFoundError) as exc:
            state.error = str(exc)
        except Exception:
            logging.getLogger("voltwatch").exception("Unexpected collection failure")
            state.error = "Collection failed. See voltwatch.log in the Voltwatch folder."
        deadline += 60
        now = time.monotonic()
        if deadline < now:
            deadline += 60 * math.ceil((now - deadline) / 60)
        time.sleep(max(0, deadline - now))


def dataset(state, hours):
    now = int(time.time())
    if state.demo:
        rows = [sample_demo(t) for t in range(now - hours * 3600, now + 1, max(60, hours * 6))]
    else:
        with sqlite3.connect(state.db) as con:
            rows = [
                json.loads(r[0])
                for r in con.execute(
                    "SELECT data FROM samples WHERE t >= ? ORDER BY t", (now - hours * 3600,)
                )
            ]
    return rows


def outage_history(state):
    now = int(time.time())
    days = 7 if state.demo else 90
    since = now - days * 86400
    if state.demo:
        episodes = summarize((sample_demo(t) for t in range(since, now + 1, 60)), now)
    else:
        episodes = history.outages(state.db, since, now)
    return {"days": days, "episodes": episodes}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        from urllib.parse import parse_qs

        state = self.server.state
        demo, vendor, bundle = state.demo, state.vendor, state.bundle
        port = self.server.server_port
        hosts = self.headers.get_all("Host", [])
        allowed = {f"localhost:{port}", f"127.0.0.1:{port}"}
        if port == 80:
            allowed.update(("localhost", "127.0.0.1"))
        if not demo and (len(hosts) != 1 or hosts[0].lower() not in allowed):
            self.send_error(403)
            return
        url = urlsplit(self.path)
        if url.path == "/api/health":
            body = json.dumps({"app": "Voltwatch", "version": VERSION}).encode()
            self.send_body(body, "application/json")
            return
        try:
            hours = int(parse_qs(url.query).get("hours", ["24"])[0])
        except ValueError:
            hours = 24
        if hours not in (1, 6, 24, 168, 720):
            hours = 24
        if url.path == "/api/outages":
            body = json.dumps(outage_history(state)).encode()
            mime = "application/json"
        elif url.path in ("/api", "/export.csv"):
            if url.path == "/export.csv":
                rows = dataset(state, hours)
                stream = io.StringIO()
                writer = csv.DictWriter(
                    stream,
                    fieldnames=["t", *dict.fromkeys([*apc.OIDS, *cyberpower.OIDS])],
                    extrasaction="ignore",
                )
                writer.writeheader()
                writer.writerows(rows)
                body = stream.getvalue().encode()
                mime = "text/csv"
            else:
                if demo:
                    rows = dataset(state, hours)
                    events = [
                        dict(t=t, name=name, detail=detail)
                        for a, b in zip(rows, rows[1:])
                        for t, name, detail in history.changes(a, b)
                    ][::-1]
                    count = len(rows)
                    points = rows[:: max(1, math.ceil(count / 600))]
                    if rows and points[-1] != rows[-1]:
                        points.append(rows[-1])
                else:
                    points, events, count = history.chart(state.db, int(time.time()) - hours * 3600)
                latest = points[-1] if points else {}
                plan = battery_plan.assess(latest, state.planning, date.today(), vendor)
                schedule = plan["due"] or plan["state"]
                if plan["estimated_window"]:
                    schedule = " – ".join(plan["estimated_window"]) + " (estimate)"
                body = json.dumps(
                    dict(
                        self_test_display=self_test_display(latest),
                        version=VERSION,
                        replace_display={1: "No", 2: "Yes"}.get(latest.get("replace")),
                        schedule_display=schedule,
                        battery_plan=plan,
                        vendor=vendor,
                        agent=AGENTS[vendor],
                        bundle=bool(bundle and bundle.is_file()),
                        demo=demo,
                        error=state.error,
                        rows=points,
                        events=events,
                        count=count,
                        host="Sample device" if demo else state.cfg.get("host", "127.0.0.1"),
                    )
                ).encode()
                mime = "application/json"
        elif url.path in ("/", "/app.js", "/style.css", "/ups.webp", "/voltwatch.zip"):
            file = (
                (ROOT / "index.html")
                if url.path == "/"
                else (bundle if url.path == "/voltwatch.zip" else ROOT / url.path[1:])
            )
            if not file or not file.is_file():
                self.send_error(404)
                return
            body = file.read_bytes()
            mime = {
                "/": "text/html; charset=utf-8",
                "/app.js": "text/javascript",
                "/style.css": "text/css",
                "/ups.webp": "image/webp",
                "/voltwatch.zip": "application/zip",
            }[url.path]
        else:
            self.send_error(404)
            return
        self.send_body(body, mime)

    def send_body(self, body, mime):
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def validate_snmp(cfg: dict) -> None:
    if not isinstance(cfg, dict):
        raise ValueError("Include a [snmp] section in connection.toml.")
    if (
        not isinstance(cfg.get("host", "127.0.0.1"), str)
        or not cfg.get("host", "127.0.0.1").strip()
    ):
        raise ValueError("Set snmp.host to the SNMP agent address.")
    if cfg.get("vendor", "apc") not in ("apc", "cyberpower"):
        raise ValueError("Set vendor to apc or cyberpower.")
    version = str(cfg.get("version", "3"))
    if version not in ("1", "3"):
        raise ValueError("Set SNMP version to 1 or 3.")
    try:
        port = int(str(cfg.get("port", 161)))
        if not 1 <= port <= 65535:
            raise ValueError
    except (TypeError, ValueError):
        raise ValueError("Set snmp.port to a UDP port between 1 and 65535.") from None
    if version == "3" and str(cfg.get("auth_protocol", "SHA256")).upper() not in (
        "SHA",
        "SHA1",
        "SHA256",
    ):
        raise ValueError("Set auth_protocol to SHA1 or SHA256.")
    for key in ("user", "auth_password", "privacy_password") if version == "3" else ("community",):
        if not isinstance(cfg.get(key), str) or not cfg[key].strip():
            raise ValueError(f"Set snmp.{key} for SNMPv{version}.")
        if key.endswith("_password") and len(cfg[key]) < 8:
            raise ValueError(f"Use at least eight characters for snmp.{key}.")


class CollectorFormatter(logging.Formatter):
    def __init__(self, cfg):
        super().__init__("%(asctime)s %(levelname)s %(message)s")
        self.secrets = [
            cfg[key] for key in ("community", "auth_password", "privacy_password") if cfg.get(key)
        ]

    def format(self, record):
        message = super().format(record)
        for secret in self.secrets:
            message = message.replace(secret, "[redacted]")
        return message


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--bind", default="127.0.0.1")
    p.add_argument("--port", type=int, default=dashboard_port())
    p.add_argument("--config", type=Path, default=ROOT / "connection.toml")
    p.add_argument("--open", action="store_true")
    p.add_argument("--bundle", type=Path, help="Optional downloadable Voltwatch ZIP")
    args = p.parse_args()
    demo = not args.config.exists()
    try:
        config = {} if demo else tomllib.loads(args.config.read_text(encoding="utf-8-sig"))
        cfg = {} if demo else config.get("snmp")
        if not demo:
            validate_snmp(cfg)
        planning = config.get("battery", {})
        battery_plan.validate(planning)
    except (ValueError, OSError) as exc:
        p.error(str(exc))
    if not demo and args.bind != "127.0.0.1":
        p.error("Use the loopback address for live telemetry.")
    state = State(demo, cfg, planning, ROOT / "history.sqlite3", args.bundle)
    server = ThreadingHTTPServer((args.bind, args.port), Handler)
    server.state = state
    if not demo:
        log = RotatingFileHandler(
            ROOT / "voltwatch.log", maxBytes=500_000, backupCount=2, encoding="utf-8"
        )
        log.setFormatter(CollectorFormatter(cfg))
        logging.getLogger("voltwatch").addHandler(log)
        history.initialize(state.db)
        threading.Thread(target=collect, args=(state,), daemon=True).start()
    print(
        f"Voltwatch at http://{args.bind}:{args.port} ({'demo' if demo else AGENTS[state.vendor]})",
        flush=True,
    )
    if args.open:
        webbrowser.open(f"http://127.0.0.1:{args.port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
