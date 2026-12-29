"""Normalize UPS activity into the same vocabulary across the four data sources."""

from bisect import bisect_left, bisect_right
from collections import defaultdict
from typing import NamedTuple

from battery_plan import service_date
from outages import MAX_GAP, UTILITY

# Stored codes are stable. Only these descriptions, never raw device log lines,
# are sent to the dashboard. The last field describes the visual emphasis.
EVENTS = {
    "battery_on": ("Power", "Power source", "On battery", "warning"),
    "restored": ("Power", "Power source", "Utility restored", "ok"),
    "utility": ("Power", "Power source", "On utility", "normal"),
    "output": ("Power", "UPS output", "Unknown", "normal"),
    "sleep": ("Power", "UPS output", "Sleeping", "normal"),
    "off": ("Power", "UPS output", "Off", "warning"),
    "reboot": ("Power", "UPS output", "Rebooting", "warning"),
    "bypass": ("Power", "UPS output", "Bypass", "warning"),
    "switched_bypass": ("Power", "UPS output", "Switched bypass", "warning"),
    "fault_bypass": ("Power", "UPS output", "Hardware failure bypass", "alert"),
    "software_bypass": ("Power", "UPS output", "Software bypass", "warning"),
    "boost_on": ("Power", "AVR boost", "Active", "warning"),
    "boost_off": ("Power", "AVR boost", "No longer active", "ok"),
    "trim_on": ("Power", "AVR trim", "Active", "warning"),
    "trim_off": ("Power", "AVR trim", "No longer active", "ok"),
    "green_on": ("Power", "Green mode", "Entered", "normal"),
    "green_off": ("Power", "Green mode", "Exited", "normal"),
    "overload": ("Power", "UPS output", "Overload", "alert"),
    "overload_clear": ("Power", "UPS output", "Overload cleared", "ok"),
    "test_start": ("Tests", "Self-test", "Started", "normal"),
    "test_pass": ("Tests", "Self-test", "Passed", "ok"),
    "test_fail": ("Tests", "Self-test", "Failed", "alert"),
    "test_other": ("Tests", "Self-test", "Unknown", "normal"),
    "battery_test": ("Tests", "Battery test", "Started", "normal"),
    "runtime_start": ("Tests", "Runtime estimation test", "Started", "normal"),
    "runtime_ok": ("Tests", "Runtime estimation test", "Successful", "ok"),
    "runtime_cancel": ("Tests", "Runtime estimation test", "Aborted", "warning"),
    "runtime_other": ("Tests", "Runtime estimation test", "Unknown", "normal"),
    "runtime_date": ("Tests", "Runtime estimation date", "Unknown", "normal"),
    "low": ("Battery", "Battery status", "Low battery", "alert"),
    "fault": ("Battery", "Battery status", "Fault", "alert"),
    "absent": ("Battery", "Battery status", "Battery disconnected", "alert"),
    "normal": ("Battery", "Battery status", "Normal", "ok"),
    "discharged": ("Battery", "Battery status", "Discharged", "warning"),
    "reconnected": ("Battery", "Battery status", "Battery reconnected", "ok"),
    "battery_unknown": ("Battery", "Battery status", "Unknown", "normal"),
    "replace": ("Battery", "Replacement indicator", "Replace battery", "alert"),
    "replace_clear": ("Battery", "Replacement indicator", "Cleared", "ok"),
    "replaced": ("Battery", "Battery maintenance", "Battery replaced", "ok"),
    "replaced_date": ("Battery", "Recorded replacement date", "Unknown", "normal"),
    "runtime_low": ("Battery", "Runtime", "Low runtime", "warning"),
    "runtime_clear": ("Battery", "Runtime", "Sufficient runtime", "ok"),
    "connected": ("Monitoring", "Communication", "Established", "ok"),
    "unavailable": ("Monitoring", "Communication", "Not established", "warning"),
    "lost": ("Monitoring", "Communication", "Lost", "alert"),
    "recovered": ("Monitoring", "Communication", "Restored", "ok"),
    "watch_lost": ("Monitoring", "APC status checks", "Interrupted", "warning"),
    "watch_back": ("Monitoring", "APC status checks", "Resumed", "ok"),
    "started": ("Monitoring", "Monitoring", "Started", "normal"),
    "stopped": ("Monitoring", "Monitoring", "Stopped", "normal"),
}

OUTPUT = {
    "Sleeping": "sleep",
    "Off": "off",
    "Rebooting": "reboot",
    "Bypass": "bypass",
    "Switched bypass": "switched_bypass",
    "Hardware failure bypass": "fault_bypass",
    "Software bypass": "software_bypass",
    "Self-test": "test_start",
    "Battery test": "battery_test",
    "Overload": "overload",
}
MODES = {"Eco mode": "green", "Boosting": "boost", "Trimming": "trim"}
BATTERY = {1: "battery_unknown", 2: "normal", 3: "low", 4: "fault", 5: "absent"}
TEST = {"Passed": "test_pass", "Failed": "test_fail", "In progress": "test_start"}
RUNTIME = {"Successful": "runtime_ok", "In progress": "runtime_start", "Aborted": "runtime_cancel"}


def status_codes(before: str | None, after: str | None, continuous: bool) -> list[str]:
    """Only claim a return, exit or clearance when both sides were observed."""
    if not after or before == after:
        return []
    codes = []
    if continuous and after != "Unknown":
        if before in MODES:
            codes.append(MODES[before] + "_off")
        elif before == "Overload":
            codes.append("overload_clear")
        elif before == "On battery" and after in UTILITY:
            codes.append("restored")
    if after in MODES:
        codes.append(MODES[after] + "_on")
    elif after == "On battery":
        codes.append("battery_on")
    elif after == "On utility":
        if before and not codes:
            codes.append("utility")
    elif before or after != "Unknown":
        codes.append(OUTPUT.get(after, "output"))
    return codes


def readings(previous: dict, row: dict):
    """Yield code and optional value for meaningful changes in full readings."""
    continuous = bool(previous) and row["t"] - previous["t"] <= MAX_GAP
    if row.get("serial") and previous.get("serial") and row["serial"] != previous["serial"]:
        continuous = False
    for code in status_codes(previous.get("status"), row.get("status"), continuous):
        yield code, row["status"] if code == "output" else ""
    battery = row.get("battery")
    if battery in BATTERY and previous.get("battery") != battery:
        if battery in (3, 4, 5) or "battery" in previous:
            yield BATTERY[battery], ""
    if row.get("replace") == 2 and previous.get("replace") != 2:
        yield "replace", ""
    elif row.get("replace") == 1 and previous.get("replace") == 2:
        yield "replace_clear", ""

    # A second successful test may finish entirely between full polls. A new
    # diagnostic date gives us the result, but does not give us its start time.
    result = row.get("test")
    changed = result != previous.get("test")
    if result in ("Passed", "Failed") and row.get("test_date") != previous.get("test_date"):
        new_test = service_date(row.get("test_date"))
        old_test = service_date(previous.get("test_date"))
        if new_test and old_test and new_test > old_test:
            changed = True
    if result and changed and ("test" in previous or result in ("In progress", "Failed")):
        code = TEST.get(result, "test_other")
        yield code, result if code == "test_other" else ""
    runtime = row.get("runtime_test")
    if (
        runtime
        and previous.get("runtime_test") != runtime
        and ("runtime_test" in previous or runtime == "In progress")
    ):
        code = RUNTIME.get(runtime, "runtime_other")
        yield code, runtime if code == "runtime_other" else ""
    for key, code in (("runtime_test_date", "runtime_date"), ("replaced", "replaced_date")):
        if key in previous and key in row and previous[key] != row[key]:
            day = service_date(row[key])
            if day and day != service_date(previous[key]):
                yield code, day.isoformat()


class Event(NamedTuple):
    t: int
    source: str
    code: str
    value: str = ""

    def display(self) -> dict:
        category, name, detail, level = EVENTS[self.code]
        return dict(
            t=self.t,
            source=self.source,
            category=category,
            name=name,
            detail=self.value or detail,
            level=level,
        )


# Tolerate small timing differences between SNMP and an export. The full
# collector can first see a change up to a minute after the status watcher.
SAMPLE_LAG = 65
STATUS_LAG = 2


def timeline(events, since: int, now: int) -> list[dict]:
    """Keep every occurrence from one source, preferring more precise times on overlap."""
    groups = defaultdict(lambda: defaultdict(list))
    # Interpret "Communication Established" in context. Store the original code
    # so that importing a shorter overlapping export cannot duplicate a recovery.
    disconnected = False
    for event in events:
        if event.source == "powerchute":
            if disconnected and event.code == "connected":
                event = event._replace(code="recovered")
            if event.code in ("lost", "unavailable"):
                disconnected = True
            elif event.code in ("started", "stopped", "connected", "recovered"):
                disconnected = False
        groups[event.code][event.source].append(event)
    # A later minute reading on battery cannot represent a dip that was
    # already over. Apply the same rule to voltage and operating modes.
    endings = {
        "battery_on": "restored",
        "boost_on": "boost_off",
        "trim_on": "trim_off",
        "green_on": "green_off",
    }
    combined = []
    for code, sources in groups.items():
        end_sources = groups.get(endings.get(code), {})
        cleared = sorted(e.t for src in ("powerchute", "status") for e in end_sources.get(src, ()))
        precise = []
        for source in ("powerchute", "status", "telemetry", "monitor", "demo"):
            if source not in sources:
                continue
            reports = sources[source]
            if not precise:
                precise.extend(reports)
                continue
            # Each higher-resolution event can explain only one observation
            # per source. Prefer the nearest one if there are multiple dips.
            times = sorted(e.t for e in precise)
            lag = STATUS_LAG if source == "status" else SAMPLE_LAG
            matched = set()
            for event in sorted(reports):
                earliest = event.t - lag
                if source == "telemetry" and cleared:
                    prior = bisect_left(cleared, event.t - STATUS_LAG)
                    if prior:
                        earliest = max(earliest, cleared[prior - 1])
                start = bisect_left(times, earliest)
                stop = bisect_right(times, event.t + STATUS_LAG)
                best = min(
                    (i for i in range(start, stop) if i not in matched),
                    key=lambda i: abs(times[i] - event.t),
                    default=None,
                )
                if best is None:
                    precise.append(event)
                else:
                    matched.add(best)
        combined.extend(precise)
    return [e.display() for e in sorted(combined, reverse=True) if since <= e.t <= now]
