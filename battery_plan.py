"""Interpret UPS service dates and calculate a traceable battery planning date."""

import re
from calendar import monthrange
from datetime import date, datetime, timedelta
from statistics import median


def service_date(value, latest=None):
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y", "%m/%d/%y"):
        try:
            day = datetime.strptime(str(value).strip(), fmt).date()
        except ValueError:
            continue
        if day.year < 1980 or (latest and day > latest):
            return None
        return day
    return None


def prediction(value):
    """Return a comparison date and display string, preserving month precision."""
    text = str(value).strip()
    day = service_date(text)
    if day:
        return day, day.isoformat()
    for fmt in (
        "%d-%b-%Y",
        "%b %d, %Y",
        "%B %d, %Y",
        "%Y-%m",
        "%Y/%m",
        "%m/%Y",
        "%m-%Y",
        "%b-%Y",
        "%B-%Y",
        "%b %Y",
        "%B %Y",
    ):
        try:
            day = datetime.strptime(text, fmt).date()
        except ValueError:
            continue
        if day.year >= 1980:
            if "%d" in fmt:
                return day, day.isoformat()
            return day.replace(day=monthrange(day.year, day.month)[1]), day.isoformat()[:7]
    return None, None


def months_after(day, months):
    year, month = divmod(day.year * 12 + day.month - 1 + months, 12)
    return date(year, month + 1, min(day.day, monthrange(year, month + 1)[1]))


def battery_history(row, settings, today):
    replaced = service_date(row.get("replaced"), today)
    original = service_date(settings.get("original_install"), today)
    manufactured = service_date(row.get("manufactured"), today)
    history = {service_date(v, today) for v in settings.get("replacement_dates", [])}
    history.discard(None)
    if replaced:
        history.add(replaced)
    if original:
        history = {d for d in history if d >= original}
    anchor = max(history) if history else original or manufactured
    origin = (
        "Latest recorded replacement"
        if history
        else "Original battery installation"
        if original
        else "UPS manufacture date (approximate)"
    )
    return replaced, original, history, anchor, origin


MODEL_INTERVALS = {r"(?<![a-z0-9])CP1000AVRLCDa(?![a-z0-9])": ("CP1000AVRLCDa", 42)}


def recommendation(row, settings, original, history, anchor):
    predictions = [(row.get("device_due"), "UPS-reported replacement date")]
    predictions.extend(
        (v, "APC battery pack or cartridge prediction") for v in row.get("pack_due", [])
    )
    for value, source in predictions:
        day, label = prediction(value)
        if day and (not anchor or day >= anchor):
            return day, source, label
    entered = service_date(settings.get("suggested_replacement"))
    if entered and (not anchor or entered >= anchor):
        return entered, "Manually entered suggested replacement date", None
    if anchor:
        months = row.get("service_months")
        if type(months) is int and 0 < months <= 1200:
            return months_after(anchor, months), f"UPS recommendation of {months} months", None
        timeline = sorted(history | ({original} if original else set()))
        spans = [(b - a).days for a, b in zip(timeline, timeline[1:])]
        if spans:
            days = round(median(spans))
            return (
                anchor + timedelta(days=days),
                f"Median of {len(spans)} recorded service interval(s), {days} days",
                None,
            )
        if months := settings.get("interval_months"):
            return (
                months_after(anchor, months),
                f"Configured planning interval of {months} months",
                None,
            )
        for pattern, (model, months) in MODEL_INTERVALS.items():
            if re.search(pattern, str(row.get("model", "")), re.I):
                return (
                    months_after(anchor, months),
                    f"{model} · {months} months observed in PowerPanel",
                    None,
                )
    return None, None, None


def assess(row, settings, today, vendor=None):
    replaced, original, history, anchor, origin = battery_history(row, settings, today)
    suggested, basis, display = recommendation(row, settings, original, history, anchor)
    days_left = (suggested - today).days if suggested else None
    state = (
        "Overdue"
        if days_left is not None and days_left < 0
        else "Due today"
        if days_left == 0
        else "Due within 30 days"
        if days_left is not None and days_left <= 30
        else "Scheduled"
        if suggested
        else "Insufficient data"
    )
    if display and len(display) == 7:
        if today.isoformat().startswith(display):
            state = "Due this month"
        days_left = None
    estimated_window = None
    if (
        not suggested
        and anchor
        and vendor == "apc"
        and re.search(r"smart[- ]?ups|\b(?:smc|smt)\d", str(row.get("model", "")), re.I)
    ):
        # Planning range for conventional Smart-UPS lead-acid batteries.
        model = str(row.get("model", ""))
        if not re.search(r"lithium|li[- ]?ion|smart[- ]?ups ultra|\b(?:smtl|srtl)", model, re.I):
            start, end = months_after(anchor, 36), months_after(anchor, 60)
            estimated_window = [start.isoformat()[:7], end.isoformat()[:7]]
            current_month = today.isoformat()[:7]
            state = (
                "Past estimated window"
                if current_month > estimated_window[1]
                else "In estimated window"
                if current_month >= estimated_window[0]
                else "Upcoming estimated window"
            )
            basis = "Voltwatch estimate · typical 3–5 year lead-acid service life"
    if vendor == "apc" and not suggested and not estimated_window:
        state = (
            "Waiting for UPS readings"
            if not row
            else "Battery start date unavailable"
            if not anchor
            else "UPS prediction unavailable"
        )
    test_date = service_date(row.get("runtime_test_date"), today)
    return dict(
        estimated_window=estimated_window,
        reported_replacement=replaced.isoformat() if replaced else None,
        anchor=anchor.isoformat() if anchor else None,
        origin=origin if anchor else None,
        due=display or (suggested.isoformat() if suggested else None),
        days=days_left,
        state=state,
        basis=basis,
        test_date=test_date.isoformat() if test_date else None,
        prior_battery=bool(test_date and anchor and test_date < anchor),
    )


def validate(settings):
    if not isinstance(settings, dict):
        raise ValueError("Use a [battery] section for battery planning.")
    if "suggested_replacement" in settings and not service_date(settings["suggested_replacement"]):
        raise ValueError("Use YYYY-MM-DD for battery.suggested_replacement.")
    dates = settings.get("replacement_dates", [])
    if not isinstance(dates, list):
        raise ValueError("battery.replacement_dates must be an array of dates.")
    for item in dates + ([settings["original_install"]] if "original_install" in settings else []):
        if not service_date(item, date.today()):
            raise ValueError("Use real past or current YYYY-MM-DD dates for battery history.")
    months = settings.get("interval_months", 1)
    if type(months) is not int or not 1 <= months <= 1200:
        raise ValueError("battery.interval_months must be a positive number of months (1–1200).")
