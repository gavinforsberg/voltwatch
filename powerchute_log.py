"""Extract recognized UPS activity and complete transfers from English PowerChute Serial Shutdown logs."""

from datetime import datetime
from pathlib import Path
from typing import NamedTuple

MAX_BYTES = 8 * 1024 * 1024
# Exact matches only. Free-form text can include account names, network
# settings and SNMP diagnostics. Never keep or display those strings.
_MESSAGES = {
    "On Battery": "battery_on",
    "No Longer On Battery": "restored",
    "On Line (Green Mode) - Entered": "green_on",
    "On Line (Green Mode) - Exited": "green_off",
    "AVR Boost Active": "boost_on",
    "AVR Boost Enabled": "boost_on",
    "AVR Boost No Longer Active": "boost_off",
    "AVR Trim Active": "trim_on",
    "AVR Trim Enabled": "trim_on",
    "AVR Trim No Longer Active": "trim_off",
    "Overload": "overload",
    "Overload Solved": "overload_clear",
    "Self Test Initiated": "test_start",
    "Self Test Started": "test_start",
    "Self Test Passed": "test_pass",
    "Self Test Failed": "test_fail",
    "Calibration Started": "runtime_start",
    "Calibration Complete": "runtime_ok",
    "Calibration Canceled": "runtime_cancel",
    "Low Battery": "low",
    "Battery Discharged": "discharged",
    "Battery Disconnected": "absent",
    "Battery Reconnected": "reconnected",
    "Battery Needs Replacing": "replace",
    "Replace Battery": "replace",
    "Battery Replaced": "replaced",
    "Insufficient Runtime Available": "runtime_low",
    "Low Runtime Available": "runtime_low",
    "Sufficient Runtime Available": "runtime_clear",
    "Monitoring Started": "started",
    "Monitoring Stopped": "stopped",
    "Communication Established": "connected",
    "Communication Lost": "lost",
    "Communication Lost While on Battery": "lost",
    "Communication Not Established": "unavailable",
    "Communication Restored": "recovered",
}
_GAPS = {"started", "stopped", "connected", "lost", "unavailable", "recovered"}
_OTHER_EVENTS = ("On Line", "AVR ", "Self Test ", "User Logged ", "SNMP", "Runtime Calibration ")


class PowerChuteLog(NamedTuple):
    transfers: list[tuple[int, int]]
    events: list[tuple[int, str]]


def _read_text(path: Path) -> str:
    try:
        if not path.is_file():
            raise OSError
        with path.open("rb") as stream:
            data = stream.read(MAX_BYTES + 1)
    except OSError:
        raise ValueError("Cannot read the PowerChute event log. Check the selected file.") from None
    if len(data) > MAX_BYTES:
        raise ValueError("Select a PowerChute event log of 8 MiB or less.")
    try:
        if data.startswith((b"\xff\xfe", b"\xfe\xff")):
            return data.decode("utf-16")
        try:
            return data.decode("utf-8-sig")
        except UnicodeDecodeError:
            return data.decode("cp1252")
    except UnicodeError:
        raise ValueError("Unsupported PowerChute event log encoding.") from None


def _events(text: str) -> dict[int, set[str]]:
    events: dict[int, set[str]] = {}
    recognized = False
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            date, clock, message = line.strip().split(maxsplit=2)
            fmt = "%m/%d/%Y" if len(date.rsplit("/", 1)[-1]) == 4 else "%m/%d/%y"
            local = datetime.strptime(f"{date} {clock}", fmt + " %H:%M:%S")
            timestamp = int(local.timestamp())
        except (ValueError, OSError, OverflowError):
            # Do not skip corrupt lines that could contain a transfer or a monitoring gap.
            raise ValueError(
                "Invalid PowerChute event log. Check the date and time format."
            ) from None
        code = _MESSAGES.get(message)
        if code:
            events.setdefault(timestamp, set()).add(code)
            recognized = True
        elif message.startswith(_OTHER_EVENTS):
            recognized = True
    if not recognized:
        raise ValueError("Select an English PowerChute Serial Shutdown EventLog.txt export.")
    return events


def read_log(path: Path) -> PowerChuteLog:
    """Interpret times as local. Only complete, unambiguous pairs become outages."""
    transfers = []
    events = []
    pending = []
    for t, codes in sorted(_events(_read_text(path)).items()):
        events.extend((t, code) for code in sorted(codes))
        # A simultaneous Green mode exit, AVR or test event must not break a pair.
        edges = codes & {"battery_on", "restored"}
        if codes & _GAPS or len(edges) > 1:
            pending.clear()
        elif "battery_on" in edges:
            pending.append(t)
        elif "restored" in edges:
            if len(pending) == 1:
                transfers.append((pending[0], t))
            pending.clear()
    return PowerChuteLog(transfers, events)


def read_transfers(path: Path) -> list[tuple[int, int]]:
    return read_log(path).transfers
