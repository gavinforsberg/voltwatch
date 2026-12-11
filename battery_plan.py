"""Interpret UPS service dates and calculate a traceable battery planning date."""
from calendar import monthrange
from datetime import date, datetime, timedelta
from statistics import median
import re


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


def months_after(day, months):
    year, month = divmod(day.year * 12 + day.month - 1 + months, 12)
    return date(year, month + 1, min(day.day, monthrange(year, month + 1)[1]))


def assess(row, settings, today):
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
    origin = ("Latest recorded replacement" if history else
              "Original battery installation" if original else "UPS manufacture date (approximate)")
    suggested = service_date(row.get("device_due"))
    if suggested and anchor and suggested < anchor:
        suggested = None
    basis = "UPS-reported replacement date" if suggested else None
    # PowerPanel's displayed schedule for this exact model spans 42 calendar months.
    model_matches = re.search(r"(?<![a-z0-9])CP1000AVRLCDa(?![a-z0-9])",
                              str(row.get("model", "")), re.IGNORECASE)
    if anchor and not suggested and model_matches:
        months = row.get("service_months")
        if isinstance(months, int) and 0 < months <= 1200:
            suggested = months_after(anchor, months)
            basis = f"UPS recommendation of {months} months"
        else:
            suggested = months_after(anchor, 42)
            basis = "CP1000AVRLCDa · 42 months observed in PowerPanel"
    entered = service_date(settings.get("suggested_replacement"))
    if not suggested and entered and (not anchor or entered >= anchor):
        suggested = entered
        basis = "Manually entered suggested replacement date"
    if anchor and not suggested:
        months = row.get("service_months")
        if isinstance(months, int) and 0 < months <= 1200:
            suggested = months_after(anchor, months)
            basis = f"UPS recommendation of {months} months"
        else:
            timeline = sorted(history | ({original} if original else set()))
            spans = [(b - a).days for a, b in zip(timeline, timeline[1:])]
            if spans:
                days = round(median(spans))
                suggested = anchor + timedelta(days=days)
                basis = f"Median of {len(spans)} recorded service interval(s), {days} days"
            elif settings.get("interval_months"):
                months = settings["interval_months"]
                suggested = months_after(anchor, months)
                basis = f"Configured planning interval of {months} months"
    days_left = (suggested - today).days if suggested else None
    state = ("Overdue" if days_left is not None and days_left < 0 else
             "Due today" if days_left == 0 else
             "Due within 30 days" if days_left is not None and days_left <= 30 else
             "Scheduled" if suggested else "Insufficient data")
    test_date = service_date(row.get("runtime_test_date"), today)
    return dict(reported_replacement=replaced.isoformat() if replaced else None, anchor=anchor.isoformat() if anchor else None, origin=origin if anchor else None,
                due=suggested.isoformat() if suggested else None, days=days_left, state=state, basis=basis,
                test_date=test_date.isoformat() if test_date else None,
                prior_battery=bool(test_date and anchor and test_date < anchor))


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
