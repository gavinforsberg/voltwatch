"""CyberPower CPS-MIB scalar instances and conversion to Voltwatch readings."""

BASE = "1.3.6.1.4.1.3808.1.1.1."
OIDS = {
    "model": "1.1.1.0",
    "serial": "1.2.3.0",
    "status": "4.1.1.0",
    "input": "3.2.1.0",
    "output": "4.2.1.0",
    "load": "4.2.3.0",
    "battery": "2.1.1.0",
    "replaced": "2.1.3.0",
    "charge": "2.2.1.0",
    "battery_voltage": "2.2.2.0",
    "temperature": "2.2.3.0",
    "runtime": "2.2.4.0",
    "replace": "2.2.5.0",
    "test": "7.2.3.0",
    "test_date": "7.2.4.0",
    "runtime_test": "7.2.7.0",
    "runtime_test_date": "7.2.8.0",
    "manufactured": "1.2.2.0",
    "service_months": "2.1.4.0",
}
TESTS = {1: "Passed", 2: "Failed", 3: "Invalid", 4: "In progress"}


OPTIONAL = {"runtime_test", "runtime_test_date", "manufactured", "service_months"}
TEXT_FIELDS = {"model", "serial", "test_date", "replaced", "runtime_test_date", "manufactured"}
STATES = {
    2: "On utility",
    3: "On battery",
    4: "Boosting",
    5: "Sleeping",
    6: "Off",
    7: "Rebooting",
    8: "Eco mode",
    9: "Bypass",
    10: "Trimming",
    11: "Overload",
}


def normalize(row):
    for key in ("input", "output", "battery_voltage"):
        if key in row:
            row[key] /= 10
    if row.get("battery") == 4:
        row["battery"] = 5  # The common dashboard uses 5 for battery absent.


AUTH = "SHA1"
RUNTIME_RESULTS = {1: "Successful", 2: "Invalid", 3: "In progress"}
