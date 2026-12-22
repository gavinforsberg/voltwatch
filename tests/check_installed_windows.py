"""Exercise the installed app on a fresh Windows runner, leaving data for upgrade checks."""

import asyncio
import ctypes
import json
import os
import secrets
import socket
import subprocess
import time
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path

from pysnmp.carrier.asyncio.dgram import udp
from pysnmp.entity import config, engine
from pysnmp.entity.rfc3413 import cmdrsp, context
from pysnmp.proto.api import v2c
from pysnmp.proto.rfc1905 import noSuchInstance

HOST = "127.0.0.1"
PORT = 18765
# CyberPower model, charge and estimated runtime in hundredths of a second.
VALUES = {
    "1.3.6.1.4.1.3808.1.1.1.1.1.1.0": v2c.OctetString("Fixture UPS"),
    "1.3.6.1.4.1.3808.1.1.1.2.2.1.0": v2c.Gauge32(80),
    "1.3.6.1.4.1.3808.1.1.1.2.2.4.0": v2c.TimeTicks(72000),
}


class Fixture(cmdrsp.GetCommandResponder):
    def handle_management_operation(self, agent, ref, ctx, pdu):
        pairs = [
            (oid, VALUES.get(str(oid), noSuchInstance)) for oid, _ in v2c.apiPDU.get_varbinds(pdu)
        ]
        self.send_varbinds(agent, ref, 0, 0, pairs)
        self.release_state_information(ref)


def get(path):
    with closing(HTTPConnection(HOST, PORT, timeout=3)) as connection:
        connection.request("GET", path)
        response = connection.getresponse()
        assert response.status == 200, (path, response.status)
        return response.read()


def check_first_launch(executable, data):
    """Confirm the clean, installed desktop actually presents setup before live use."""
    user = ctypes.WinDLL("user32")
    find_window = user.FindWindowW
    find_window.restype = ctypes.c_void_p
    find_window.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p]
    process_id = ctypes.c_ulong()
    app = subprocess.Popen([executable], cwd=data, env=dict(os.environ, VOLTWATCH_PORT=str(PORT)))
    try:
        deadline = time.monotonic() + 35
        while time.monotonic() < deadline:
            assert app.poll() is None, "Desktop exited during first launch"
            handle = find_window(None, "Connection Setup")
            if handle:
                user.GetWindowThreadProcessId(ctypes.c_void_p(handle), ctypes.byref(process_id))
                if process_id.value == app.pid:
                    assert json.loads(get("/api"))["demo"]
                    assert not (data / "connection.toml").exists()
                    print("Connection Setup opened in a clean Windows installation.")
                    return
            time.sleep(0.25)
        raise TimeoutError("Missing first-run Connection Setup window")
    finally:
        if app.poll() is None:
            subprocess.run(["taskkill.exe", "/PID", str(app.pid), "/T", "/F"], check=True)
            app.wait(timeout=10)


def check_desktop(executable, data):
    app = subprocess.Popen([executable], cwd=data, env=dict(os.environ, VOLTWATCH_PORT=str(PORT)))
    try:
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            assert app.poll() is None, "Desktop exited before collecting a reading"
            try:
                result = json.loads(get("/api"))
            except ConnectionRefusedError:
                time.sleep(0.25)
                continue
            assert not result["demo"] and result["vendor"] == "cyberpower"
            assert not result["error"], result["error"]
            if result["rows"]:
                break
            time.sleep(0.25)
        else:
            raise TimeoutError("No SNMP reading from the installed desktop")
        row = result["rows"][-1]
        assert (row["model"], row["charge"], row["runtime"]) == ("Fixture UPS", 80, 12)
        assert (data / "history.sqlite3").is_file()
        assert json.loads(get("/api/health"))["app"] == "Voltwatch"
        assert b"/api" in get("/app.js")
        print("Installed desktop collected an encrypted SNMPv3 reading and served the dashboard.")
    finally:
        if app.poll() is None:
            subprocess.run(["taskkill.exe", "/PID", str(app.pid), "/T", "/F"], check=True)
            app.wait(timeout=10)


async def main():
    local = Path(os.environ["LOCALAPPDATA"])
    executable = local / "Programs" / "Voltwatch" / "Voltwatch.exe"
    data = local / "Voltwatch"
    if not executable.is_file():
        raise FileNotFoundError(executable)
    data.mkdir(exist_ok=True)
    if any(
        p.name not in {"connection.example.toml", "connection.cyberpower.example.toml"}
        for p in data.iterdir()
    ):
        raise RuntimeError("This check requires a fresh Voltwatch data folder.")

    with socket.socket() as probe:
        probe.bind((HOST, PORT))
    check_first_launch(executable, data)
    auth, privacy = secrets.token_hex(10), secrets.token_hex(10)
    agent = engine.SnmpEngine()
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind((HOST, 0))
        port = sock.getsockname()[1]
        config.add_transport(agent, udp.DOMAIN_NAME, udp.UdpTransport().open_server_mode(sock=sock))
        config.add_v3_user(
            agent, "fixture", config.USM_AUTH_HMAC96_SHA, auth, config.USM_PRIV_CFB128_AES, privacy
        )
        Fixture(agent, context.SnmpContext(agent))
        with (data / "connection.toml").open("x", encoding="utf-8") as profile:
            profile.write(
                f'[snmp]\nvendor = "cyberpower"\nhost = "{HOST}"\nport = {port}\n'
                'version = 3\nuser = "fixture"\nauth_protocol = "SHA1"\n'
                f'auth_password = "{auth}"\nprivacy_password = "{privacy}"\n'
            )
        await asyncio.to_thread(check_desktop, executable, data)
    finally:
        agent.close_dispatcher()


if __name__ == "__main__":
    asyncio.run(main())
