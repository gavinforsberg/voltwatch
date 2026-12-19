"""Read one external UPS from macOS IOKit without claiming its USB interface."""

import ctypes
import math
import plistlib
import sys
import time
from contextlib import ExitStack
from ctypes import c_long, c_void_p

# USB vendor IDs reported in the IOPS power-source dictionary.
MANUFACTURERS = {0x051D: "APC", 0x0764: "CyberPower"}
POWER_STATES = {"AC Power": "On utility", "Battery Power": "On battery"}


def _power_sources() -> list[dict]:
    """Read a single consistent IOPowerSources snapshot and release all owned CF objects."""
    if sys.platform != "darwin":
        raise ConnectionError("Native USB monitoring requires macOS.")

    try:
        io = ctypes.CDLL("/System/Library/Frameworks/IOKit.framework/IOKit")
        cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    except OSError as exc:
        raise ConnectionError("Could not open the macOS power-source frameworks.") from exc

    # CFIndex and CFPropertyListFormat are signed long on both Intel and Apple Silicon.
    def bind(function, result, *args):
        function.argtypes = args
        function.restype = result
        return function

    snapshot = bind(io.IOPSCopyPowerSourcesInfo, c_void_p)
    sources = bind(io.IOPSCopyPowerSourcesList, c_void_p, c_void_p)
    description = bind(io.IOPSGetPowerSourceDescription, c_void_p, c_void_p, c_void_p)
    count = bind(cf.CFArrayGetCount, c_long, c_void_p)
    item = bind(cf.CFArrayGetValueAtIndex, c_void_p, c_void_p, c_long)
    serialize = bind(
        cf.CFPropertyListCreateData, c_void_p, c_void_p, c_void_p, c_long, ctypes.c_ulong, c_void_p
    )
    length = bind(cf.CFDataGetLength, c_long, c_void_p)
    data = bind(cf.CFDataGetBytePtr, c_void_p, c_void_p)
    release = bind(cf.CFRelease, None, c_void_p)

    with ExitStack() as stack:

        def owned(pointer):
            if not pointer:
                raise ConnectionError(
                    "macOS could not read the power-source list. Retrying shortly."
                )
            stack.callback(release, pointer)
            return pointer

        info = owned(snapshot())
        handles = owned(sources(info))
        result = []
        for index in range(count(handles)):
            # The array's entries and their descriptions are borrowed from the snapshot.
            source = description(info, item(handles, index))
            if not source:
                continue
            # kCFPropertyListBinaryFormat_v1_0 = 200. Keep the bytes alive until copied.
            raw = owned(serialize(None, source, 200, 0, None))
            value = plistlib.loads(ctypes.string_at(data(raw), length(raw)))
            if isinstance(value, dict):
                result.append(value)
        return result


def _number(value):
    """Reject booleans and non-finite readings before encoding the sample as JSON."""
    if type(value) in (int, float) and math.isfinite(value):
        return value
    return None


def _text(value):
    return value.strip() if isinstance(value, str) else ""


def poll() -> dict:
    """Normalize IOPSKeys.h values without borrowing any readings from a Mac battery."""
    candidates = [
        source
        for source in _power_sources()
        if source.get("Type") == "UPS"
        and source.get("Transport Type") in ("USB", "UNK", None)
        and source.get("Is Present", True)
    ]
    if not candidates:
        raise ConnectionError("macOS sees no USB UPS. Check its USB data cable and power.")
    if len(candidates) > 1:
        raise ConnectionError("macOS sees multiple UPS units. Connect one USB UPS to monitor.")

    source = candidates[0]
    state = source.get("Power Source State")
    if state == "Off Line":
        raise ConnectionError(
            "macOS reports the UPS is offline. Check its USB data cable and power."
        )
    row = {
        "t": int(time.time()),
        "status": POWER_STATES.get(_text(state), "Unknown"),
        "model": _text(source.get("Name")) or "USB UPS",
    }
    vendor = MANUFACTURERS.get(_number(source.get("Vendor ID"))) or _text(
        source.get("Manufacturer")
    )
    if vendor:
        row["manufacturer"] = vendor
    serial = _text(source.get("Hardware Serial Number"))
    if serial:
        row["serial"] = serial

    # IOKit can use either percentages or absolute capacity units.
    current = _number(source.get("Current Capacity"))
    maximum = _number(source.get("Max Capacity"))
    if current is not None and maximum and 0 <= current <= maximum:
        row["charge"] = round(current / maximum * 100, 1)

    charging = source.get("Is Charging")
    if isinstance(charging, bool):
        row["charging"] = charging

    # Time to Empty is in minutes and is valid only on battery. -1 means calculating.
    minutes = _number(source.get("Time to Empty"))
    if row["status"] == "On battery" and not charging and minutes is not None and minutes >= 0:
        row["runtime"] = minutes
    voltage = _number(source.get("Voltage"))
    if voltage is not None and voltage > 0:
        row["source_voltage"] = voltage / 1000
    temperature = _number(source.get("Temperature"))
    if temperature is not None:
        row["temperature"] = temperature

    health = source.get("BatteryHealth")
    if (
        source.get("Internal Failure")
        or health == "Poor"
        or source.get("BatteryHealthCondition") == "Permanent Battery Failure"
    ):
        row["battery"] = 4
    elif health == "Good":
        row["battery"] = 2
    return row
