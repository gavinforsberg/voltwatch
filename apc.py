"""APC PowerNet MIB readings."""

from datetime import date

import battery_plan

BASE = "1.3.6.1.4.1.318.1.1.1."
# APC PowerNet MIB scalar instances. Runtime is reported in hundredths of a second.
OIDS = {
    "comm": "8.1.0",
    "battery_voltage": "2.2.8.0",
    "model": "1.1.1.0",
    "serial": "1.2.3.0",
    "battery": "2.1.1.0",
    "replaced": "2.1.3.0",
    "charge": "2.2.1.0",
    "temperature": "2.2.2.0",
    "runtime": "2.2.3.0",
    "replace": "2.2.4.0",
    "input": "3.2.1.0",
    "output": "4.2.1.0",
    "load": "4.2.3.0",
    "status": "4.1.1.0",
    "test": "7.2.3.0",
    "test_date": "7.2.4.0",
    "runtime_test": "7.2.6.0",
    "runtime_test_date": "7.2.7.0",
    "manufactured": "1.2.2.0",
    "device_due": "2.2.21.0",
}
TESTS = {1: "Passed", 2: "Failed", 3: "Invalid", 4: "In progress"}


OPTIONAL = {"runtime_test", "runtime_test_date", "manufactured", "device_due"}
TEXT_FIELDS = {
    "model",
    "serial",
    "test_date",
    "replaced",
    "runtime_test_date",
    "manufactured",
    "device_due",
}
STATES = {
    2: "On utility",
    3: "On battery",
    4: "Boosting",
    5: "Sleeping",
    6: "Bypass",
    7: "Off",
    8: "Rebooting",
    9: "Switched bypass",
    10: "Hardware failure bypass",
    11: "Software bypass",
    12: "Trimming",
    13: "Eco mode",
    15: "Battery test",
    28: "Self-test",
}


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
            if oid <= cursor or oid[: len(prefix)] != prefix:
                break
            day, label = battery_plan.prediction(value.prettyPrint())
            if day:
                dates.add((day, label))
            cursor = oid
    return [label for _, label in sorted(dates)]


async def enrich(row, get_next, planning):
    if not battery_plan.assess(row, planning, date.today())["due"]:
        dates = await apc_pack_dates(get_next)
        if dates:
            row["pack_due"] = dates


def normalize(row):
    if row.get("comm") == 2:
        raise ConnectionError(
            "PowerChute reports lost communication with the UPS. Check the USB connection."
        )


AUTH = "SHA256"
RUNTIME_RESULTS = {
    1: "Successful",
    2: "Invalid",
    3: "In progress",
    4: "Refused",
    5: "Aborted",
    6: "Pending",
    7: "Unknown",
}
