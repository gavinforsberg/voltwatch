"""Voltwatch local UPS monitor. Run with Python 3.11 or newer."""
import battery_plan
import cyberpower
from outages import summarize

import argparse
import asyncio
import csv
import io
import json
import math
import sqlite3
import threading
import time
import tomllib
import webbrowser
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
BASE = "1.3.6.1.4.1.318.1.1.1."
# APC PowerNet MIB scalar instances. Runtime is reported in hundredths of a second.
OIDS = {
    "comm": "8.1.0", "battery_voltage":"2.2.8.0", "model": "1.1.1.0", "serial": "1.2.3.0", "battery": "2.1.1.0",
    "replaced": "2.1.3.0", "charge": "2.2.1.0", "temperature": "2.2.2.0",
    "runtime": "2.2.3.0", "replace": "2.2.4.0", "input": "3.2.1.0",
    "output": "4.2.1.0", "load": "4.2.3.0", "status": "4.1.1.0",
    "test": "7.2.3.0", "test_date": "7.2.4.0",
    "runtime_test": "7.2.6.0", "runtime_test_date": "7.2.7.0",
    "manufactured": "1.2.2.0", "device_due": "2.2.21.0"
}
STATES = {2:"On utility",3:"On battery",4:"Boosting",5:"Sleeping",6:"Bypass",7:"Off",8:"Rebooting",9:"Switched bypass",10:"Hardware failure bypass",11:"Software bypass",12:"Trimming"}
TESTS = {1:"Passed",2:"Failed",3:"Invalid",4:"In progress"}
def self_test_display(row):
    result = row.get("test")
    if result in ("Passed", "Failed"):
        run_date = battery_plan.service_date(row.get("test_date"), date.today())
        if run_date:
            return f"{result} · {run_date:%m/%d/%Y}"
    return result


def sample_demo(t):
    phase = (t % 86400) / 86400
    outage = 0.55 < phase < 0.565
    load = round(32 + 3*math.sin(t/2800) + 1.7*math.cos(t/680),1)
    return dict(t=t,model="Smart-UPS C 1000",serial="DEMO-1000",status="On battery" if outage else "On utility",
                charge=round(100-12*min(1,(phase-.55)/.015),1) if outage else round(88+12*(phase-.565)/.03,1) if .565 <= phase < .595 else 100,
                input=0 if outage else round(120+1.1*math.sin(t/930),1),output=120,load=load,runtime=round(43-(load-32)*.7,1),
                battery_voltage=27,temperature=26,replace=1,battery=2,test="Passed",runtime_test="Successful",runtime_test_date="2026-01-15",device_due="2028-02-14",test_date=datetime.fromtimestamp(t-86400).strftime("%Y-%m-%d"),replaced="2025-02-14")

AGENTS = {"apc": "PowerChute", "cyberpower": "PowerPanel Business Local"}


async def apc_pack_dates(get_next):
    dates = set()
    for column in ("2.3.10.2.1.8", "2.3.10.4.1.7"):
        prefix = tuple(map(int, (BASE + column).split(".")))
        cursor = prefix
        for _ in range(64):
            err, status, _, pairs = await get_next(cursor)
            if err or status or not pairs:
                break
            oid, value = pairs[0]
            oid = tuple(oid)
            if oid <= cursor or oid[:len(prefix)] != prefix:
                break
            day, label = battery_plan.prediction(value.prettyPrint())
            if day:
                dates.add((day, label))
            cursor = oid
    return [label for _, label in sorted(dates)]


async def poll(cfg):
    from pysnmp.hlapi.v3arch.asyncio import (SnmpEngine,UdpTransportTarget,CommunityData,UsmUserData,ContextData,ObjectType,ObjectIdentity,get_cmd,next_cmd,usmHMACSHAAuthProtocol,usmHMAC192SHA256AuthProtocol,usmAesCfb128Protocol)
    vendor = cfg.get("vendor", "apc")
    is_cyberpower = vendor == "cyberpower"
    base, oids = (cyberpower.BASE, cyberpower.OIDS) if is_cyberpower else (BASE, OIDS)
    auth_name = cfg.get("auth_protocol", "SHA1" if is_cyberpower else "SHA256").upper()
    engine = SnmpEngine()
    try:
        host, port = cfg.get("host", "127.0.0.1"), int(cfg.get("port", 161))
        target = await UdpTransportTarget.create((host, port), timeout=3, retries=1)
        if str(cfg.get("version","3")) == "3":
            auth=UsmUserData(cfg["user"],cfg["auth_password"],cfg["privacy_password"],authProtocol={"SHA":usmHMACSHAAuthProtocol,"SHA1":usmHMACSHAAuthProtocol,"SHA256":usmHMAC192SHA256AuthProtocol}[auth_name],privProtocol=usmAesCfb128Protocol)
        else:
            auth=CommunityData(cfg["community"],mpModel=0)
        row={"t":int(time.time())}
        async def read(key,oid):
            err,status,_,pairs=await get_cmd(engine,auth,target,ContextData(),ObjectType(ObjectIdentity(base+oid)),lookupMib=False)
            optional = key in ("runtime_test", "runtime_test_date", "manufactured", "device_due", "service_months")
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
                raise ConnectionError(f"SNMP {kind} at {host}:{port} (UDP), reading {key}. " + hints.get(kind, "Review the applied SNMP profile."))

            if optional and status:
                return
            if status and int(status)!=2: raise ConnectionError(f"SNMP agent at {host}:{port} returned {status.prettyPrint()} for {key}. Check Read access.")
            if status or not pairs: return
            val=pairs[0][1]
            if val.__class__.__name__ in ("NoSuchObject","NoSuchInstance","EndOfMibView"): return
            if key in ("model","serial","test_date","replaced","runtime_test_date","manufactured","device_due"):
                # PowerNet DisplayString values may include trailing NUL padding.
                row[key] = (val.asOctets().decode("ascii", errors="replace").strip("\x00 ")
                            if hasattr(val, "asOctets") else val.prettyPrint())
            else: row[key]=int(val)
        for key, oid in oids.items():
            await read(key, oid)
        if row.get("comm")==2: raise ConnectionError("PowerChute reports lost communication with the UPS. Check the USB connection.")
        for key in ("charge","runtime","input","output","load","temperature","battery_voltage"):
            if row.get(key)==-1: row.pop(key)
        if len(row)==1: raise ConnectionError(f"No supported {vendor.upper()} readings were returned. Verify the selected vendor and SNMP agent.")
        if not is_cyberpower and not battery_plan.assess(row, {}, date.today())["due"]:
            async def get_next(cursor):
                return await next_cmd(engine, auth, target, ContextData(),
                                      ObjectType(ObjectIdentity(cursor)), lookupMib=False)
            dates = await apc_pack_dates(get_next)
            if dates:
                row["pack_due"] = dates
        if is_cyberpower: cyberpower.normalize(row)
        if "runtime" in row: row["runtime"]=round(row["runtime"]/6000,1)
        if "status" in row: row["status"]=(cyberpower.STATES if is_cyberpower else STATES).get(row["status"],"Unknown")
        if "runtime_test" in row:
            results = {1: "Successful", 2: "Invalid", 3: "In progress"}
            if not is_cyberpower:
                results.update({4: "Refused", 5: "Aborted", 6: "Pending", 7: "Unknown"})
            row["runtime_test"] = results.get(row["runtime_test"], "Unknown")
        if "test" in row: row["test"]=TESTS.get(row["test"],"Unknown")
        return row
    finally: engine.close_dispatcher()

def collect(cfg,db):
    global error
    while True:
        try:
            row=asyncio.run(poll(cfg))
            with sqlite3.connect(db) as con:
                con.execute("INSERT OR REPLACE INTO samples VALUES (?,?)",(row["t"],json.dumps(row)))
                con.execute("DELETE FROM samples WHERE t < ?",(row["t"]-90*86400,))
            error=""
        except Exception as exc:
            error=str(exc) if isinstance(exc,(ConnectionError,ModuleNotFoundError)) else "Collection failed. Check connection.toml and the SNMP configuration."
        time.sleep(60)

def dataset(hours):
    now=int(time.time())
    if demo:
        rows=[sample_demo(t) for t in range(now-hours*3600,now+1, max(60,hours*6))]
    else:
        with sqlite3.connect(db) as con:
            rows=[json.loads(r[0]) for r in con.execute("SELECT data FROM samples WHERE t >= ? ORDER BY t",(now-hours*3600,))]
    return rows

def outage_history():
    now = int(time.time())
    days = 7 if demo else 90
    since = now - days * 86400
    if demo:
        episodes = summarize((sample_demo(t) for t in range(since, now + 1, 60)), now)
    else:
        with sqlite3.connect(db) as con:
            samples = con.execute("SELECT data FROM samples WHERE t >= ? ORDER BY t", (since,))
            episodes = summarize((json.loads(item[0]) for item in samples), now)
    return {"days": days, "episodes": episodes}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        from urllib.parse import parse_qs
        url=urlsplit(self.path)
        try: hours=int(parse_qs(url.query).get("hours",["24"])[0])
        except ValueError: hours=24
        if hours not in (1,6,24,168,720): hours=24
        if url.path == "/api/outages":
            body = json.dumps(outage_history()).encode()
            mime = "application/json"
        elif url.path in ("/api","/export.csv"):
            rows=dataset(hours)
            if url.path=="/export.csv":
                stream=io.StringIO()
                writer=csv.DictWriter(stream,fieldnames=["t", *dict.fromkeys([*OIDS, *cyberpower.OIDS])],extrasaction="ignore")
                writer.writeheader()
                writer.writerows(rows)
                body=stream.getvalue().encode(); mime="text/csv"
            else:
                events=[]
                for a,b in zip(rows,rows[1:]):
                    for k,label in (("status","Power source"),("test","Self-test"),("replace","Replacement indicator"),("battery","Battery status"),("runtime_test","Runtime estimation test"),("runtime_test_date","Runtime estimation date"),("replaced","Recorded replacement date")):
                        if k in a and k in b and a[k]!=b[k]: events.append({"t":b["t"],"name":label,"detail":str(b[k])})
                step=max(1,math.ceil(len(rows)/600))
                points=rows[::step]
                if rows and points[-1]!=rows[-1]: points.append(rows[-1])
                latest = dict(rows[-1]) if rows else {}
                body=json.dumps(dict(self_test_display=self_test_display(latest),battery_plan=battery_plan.assess(latest, planning, date.today(), vendor),vendor=vendor,agent=AGENTS[vendor],bundle=bundle.is_file(),demo=demo,error=error,rows=points,events=events[::-1],count=len(rows),host="Sample device" if demo else cfg.get("host","127.0.0.1"))).encode(); mime="application/json"
        elif url.path in ("/","/app.js","/style.css","/ups.webp","/voltwatch.zip"):
            file=(ROOT/"index.html") if url.path=="/" else (bundle if url.path=="/voltwatch.zip" else ROOT/url.path[1:])
            if not file.exists(): self.send_error(404); return
            body=file.read_bytes()
            mime={"/":"text/html; charset=utf-8","/app.js":"text/javascript","/style.css":"text/css","/ups.webp":"image/webp","/voltwatch.zip":"application/zip"}[url.path]
        else: self.send_error(404); return
        self.send_response(200); self.send_header("Content-Type",mime); self.send_header("Cache-Control","no-store")
        self.send_header("Content-Length",str(len(body))); self.end_headers(); self.wfile.write(body)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--bind",default="127.0.0.1"); p.add_argument("--port",type=int,default=8765)
    p.add_argument("--config",type=Path,default=ROOT/"connection.toml"); p.add_argument("--open",action="store_true")
    args=p.parse_args()
    demo = not args.config.exists()
    config = {} if demo else tomllib.loads(args.config.read_text(encoding="utf-8-sig"))
    cfg = {} if demo else config["snmp"]
    planning = config.get("battery", {})
    try:
        battery_plan.validate(planning)
    except ValueError as exc:
        p.error(str(exc))
    vendor = cfg.get("vendor", "apc")
    if vendor not in AGENTS: p.error("Set vendor in [snmp] to apc or cyberpower.")
    if str(cfg.get("version", "3")) not in ("1", "3"): p.error("Set SNMP version to 1 or 3.")
    if str(cfg.get("auth_protocol", "SHA256")).upper() not in ("SHA", "SHA1", "SHA256"):
        p.error("Set auth_protocol to SHA1 or SHA256.")
    if not demo and args.bind!="127.0.0.1": p.error("Use the loopback address for live telemetry.")
    bundle=ROOT.parents[1]/"output"/"voltwatch.zip"; error=""
    server=ThreadingHTTPServer((args.bind,args.port),Handler)
    if not demo:
        db=ROOT/"history.sqlite3"
        with sqlite3.connect(db) as con:
            con.execute("CREATE TABLE IF NOT EXISTS samples(t INTEGER PRIMARY KEY,data TEXT NOT NULL)")
        threading.Thread(target=collect,args=(cfg,db),daemon=True).start()
    print(f"Voltwatch at http://{args.bind}:{args.port} ({'demo' if demo else AGENTS[vendor]})",flush=True)
    if args.open: webbrowser.open(f"http://127.0.0.1:{args.port}")
    server.serve_forever()
