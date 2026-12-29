"""Summarize on-battery readings and reconcile them with precise transfer times."""

from collections import Counter

MAX_GAP = 150
UTILITY = {"On utility", "Boosting", "Trimming", "Eco mode"}


def summarize(samples, now):
    episodes = []
    previous = None
    active = None

    def finish(outcome):
        active["outcome"] = outcome
        loads = active.pop("loads")
        active["average_load"] = round(sum(loads) / len(loads), 1) if loads else None
        episodes.append(active)

    for row in samples:
        status = row.get("status")
        continuous = previous is not None and row["t"] - previous["t"] <= MAX_GAP
        if continuous and row.get("serial") and previous.get("serial"):
            continuous = row["serial"] == previous["serial"]
        if active and (not continuous or status != "On battery"):
            if continuous and status in UTILITY:
                active["restored"] = row["t"]
                finish("Utility restored")
            else:
                finish("Observation interrupted")
            active = None
        if status == "On battery":
            if active is None:
                active = {
                    "start": row["t"],
                    "observed_transfer": continuous and previous.get("status") in UTILITY,
                    "initial_runtime": row.get("runtime"),
                    "first_charge": row.get("charge"),
                    "loads": [],
                    "samples": 0,
                    "restored": None,
                }
            active["last"] = row["t"]
            active["last_charge"] = row.get("charge")
            active["samples"] += 1
            if row.get("load") is not None:
                active["loads"].append(row["load"])
        previous = row
    if active:
        finish("On battery" if now - active["last"] <= MAX_GAP else "Observation interrupted")
    return episodes[::-1]


# PowerChute and the local SNMP agent can report the same switch a few seconds apart.
_REPORT_LAG = 2


def _battery_end(row: dict) -> int:
    # Only PowerChute gives an actual transition time. For sampled data the next
    # utility reading might be a minute later, well past a second, unrelated dip.
    return row["restored"] if row.get("source") == "powerchute" else row["last"]


def _separate(earlier: dict, later: dict) -> bool:
    # A new, sustained outage can start immediately after a brief transfer.
    end = earlier["restored"]
    return end is not None and later["start"] >= end and _battery_end(later) > end + _REPORT_LAG


def _combine(precise: dict, sampled: dict) -> dict:
    row = precise.copy()
    # A minute-based episode can span several distinct short transfers. Never
    # attribute charge or load from outside a known transfer to that transfer.
    first = not row["observed_transfer"] or sampled["start"] >= row["start"] - _REPORT_LAG
    last = row["restored"] is None or sampled["last"] <= row["restored"] + _REPORT_LAG
    fields = ["serial"]
    if first:
        fields.extend(("first_charge", "initial_runtime"))
    if last:
        fields.append("last_charge")
    if first and last:
        fields.append("average_load")
    if not row.get("samples") and sampled.get("samples"):
        row["samples"] = sampled["samples"] if first and last else int(first or last)
    for field in fields:
        if row.get(field) is None and sampled.get(field) is not None:
            row[field] = sampled[field]

    if row.get("source") == "powerchute":
        return row
    # The fast watcher may have started late or lost contact during a transfer.
    if not row["observed_transfer"] and sampled["start"] <= row["start"]:
        row.update(start=sampled["start"], observed_transfer=sampled["observed_transfer"])
    if row["restored"] is None:
        if sampled["last"] > row["last"]:
            row.update(last=sampled["last"], outcome=sampled["outcome"])
        if sampled["restored"] is not None and sampled["restored"] > row["last"]:
            row.update(restored=sampled["restored"], outcome=sampled["outcome"])
    return row


def _overlay(precise: list[dict], sampled: list[dict]) -> list[dict]:
    """Prefer overlapping battery observations over nearby matches due to lag."""
    if not precise or not sampled:
        return precise + sampled
    rows = sorted(precise, key=lambda row: row["start"])
    matches = []
    first = 0
    for i, sample in sorted(enumerate(sampled), key=lambda item: item[1]["start"]):
        start = sample["start"]
        while first < len(rows) and _battery_end(rows[first]) < start - _REPORT_LAG:
            first += 1
        for j in range(first, len(rows)):
            row = rows[j]
            if row["start"] > sample["last"] + _REPORT_LAG:
                break
            if _separate(row, sample) or _separate(sample, row):
                continue
            gap = max(row["start"], start) - min(_battery_end(row), sample["last"])
            if gap <= _REPORT_LAG:
                matches.append((gap, abs(row["start"] - start), i, j))

    # A slow reading can straddle several fast transfers. Match it only once,
    # without joining those distinct transfers or counting their metrics twice.
    # Reserve scarce matches first. With a burst of dips, a delayed observation
    # may be near two logged switches while the next one has only one candidate.
    options = Counter(i for _, _, i, _ in matches)
    targets = Counter(j for _, _, _, j in matches)
    matches.sort(key=lambda pair: (options[pair[2]] + targets[pair[3]], pair))
    used, filled = set(), set()
    for _, _, i, j in matches:
        if i in used:
            continue
        row, sample = rows[j], sampled[i]
        if row.get("serial") and sample.get("serial") and row["serial"] != sample["serial"]:
            continue
        if j in filled:
            # A restart can leave multiple fragments inside a single logged outage.
            partial = not sample["observed_transfer"] or sample["restored"] is None
            if not (
                partial and row["start"] <= sample["start"] <= sample["last"] <= _battery_end(row)
            ):
                continue
        rows[j] = _combine(row, sample)
        used.add(i)
        filled.add(j)
    return rows + [row for i, row in enumerate(sampled) if i not in used]


def merge(episodes: list[dict], watched: list[dict], logged: list[dict]) -> list[dict]:
    """Reconcile telemetry, fast status checks and paired PowerChute events, newest first."""
    rows = _overlay(_overlay(logged, watched), episodes)
    return sorted(rows, key=lambda row: row["start"], reverse=True)
