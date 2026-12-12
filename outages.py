"""Summarize contiguous on-battery readings from the existing telemetry history."""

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
