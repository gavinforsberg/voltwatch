"""Extract complete battery transfers from English PowerChute Serial Shutdown logs."""

from datetime import datetime
from pathlib import Path

MAX_BYTES = 8 * 1024 * 1024
_ON = "On Battery"
_OFF = "No Longer On Battery"
_GAPS = {
    "Monitoring Started",
    "Monitoring Stopped",
    "Communication Established",
    "Communication Lost",
    "Communication Not Established",
    "Communication Restored",
}
_OTHER_EVENTS = ("On Line", "AVR ", "Self Test ", "User Logged ", "SNMP", "Runtime Calibration ")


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
        if message in (_ON, _OFF) or message in _GAPS:
            events.setdefault(timestamp, set()).add(message)
            recognized = True
        elif message.startswith(_OTHER_EVENTS):
            recognized = True
    if not recognized:
        raise ValueError("Select an English PowerChute Serial Shutdown EventLog.txt export.")
    return events


def read_transfers(path: Path) -> list[tuple[int, int]]:
    """Return sorted, unique (start, end) epoch seconds, interpreting dates as local time.

    Unreadable or unrecognized exports raise ValueError without disclosing file contents.
    """
    transfers = []
    starts = []
    for timestamp, messages in sorted(_events(_read_text(path)).items()):
        # Equal rows are duplicates. Different transitions in one second have
        # no reliable order, and monitoring gaps invalidate pending transfers.
        if messages == {_ON}:
            starts.append(timestamp)
            continue
        if messages == {_OFF} and len(starts) == 1:
            transfers.append((starts[0], timestamp))
        starts.clear()
    return transfers
