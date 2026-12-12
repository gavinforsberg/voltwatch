# Runtime tests and replacement planning

Open **Battery health**. Voltwatch polls the runtime estimation/calibration result and last test date with read-only SNMP GET requests. A UPS self-test has a separate result and date. Runtime in minutes is the UPS's live estimate at current load. The calibration result objects expose a status and date, with no historical measured-duration field. A dated calibration before the battery start date is marked as belonging to an earlier battery. Unsupported fields display as unavailable.

The desktop and dashboard refresh the suggested replacement date. If the UPS reports a valid recommendation directly, Voltwatch uses it. Otherwise it adds the reported recommended battery life in months to the latest valid replacement date. For an original battery it uses the configured installation date, or the UPS manufacture date as an approximation. Unset dates such as 12/31/1969, future installation dates, and unavailable intervals do not generate artificial deadlines. Dates within 30 days, due today, and overdue have distinct statuses. The hardware replacement indicator is monitored independently.

## APC predictive replacement

Voltwatch first checks the UPS recommendation in the APC PowerNet MIB. When that date is missing or predates the current battery, it checks the cartridge and pack replacement-date columns and uses the earliest applicable prediction. The schedule can show **Overdue** while the UPS replace-battery alarm reads **No**. A month-only prediction stays due throughout that month.

For conventional lead-acid APC Smart-UPS models, Voltwatch automatically shows an **estimated replacement window** when a reported prediction, known service interval, and replacement history cannot supply a date. The window spans three to five years after the latest recorded battery installation or replacement. When only the UPS manufacture date is available, Voltwatch identifies that approximation under **Start date source**. A newer reported replacement moves the window. If both dates are missing, the schedule identifies the missing input.

The desktop window and the Battery health dashboard update from the existing PowerChute SNMP connection. A date shown only on PowerChute’s web page can differ from the age-based estimate. Firefox and Edge can both remain closed.

## Automatic CP1000AVRLCDa schedule

Voltwatch recognizes the CP1000AVRLCDa model in the SNMP model name. When the agent omits its service interval, Voltwatch adds 42 calendar months to the battery start date. This interval was inferred from a PowerPanel Local schedule for this model. A directly reported due date or valid device interval takes priority. A valid manually entered suggestion takes precedence over calculated dates. The 42-month estimate applies after service history and configured intervals. The next poll after changing the replacement date in PowerPanel uses the new date.

## Use a suggested date displayed in PowerPanel for other models

The CyberPower CPS-MIB describes last replacement date and recommended lifetime in months. It does not define the suggested calendar date shown in PowerPanel. Battery Health shows the raw replacement date and interval returned by SNMP to help diagnose missing inputs.

You can enter the displayed suggestion in the existing [battery] section of connection.toml, creating that section once if needed. For example:

```toml
[battery]
suggested_replacement = "2029-11-15"
```

Replace the example with the actual date shown in PowerPanel. Restart Voltwatch. The saved date is used ahead of calculated dates and is labeled manually entered. A valid directly reported device due date takes precedence. Update or remove the manual entry whenever the battery is changed or PowerPanel revises its suggestion. A manual due date older than the known battery start is ignored.

## Optional local history

If PowerPanel supplies a replacement date and recommended life, no configuration changes are needed. When the device omits the interval, Voltwatch can use the median number of days between confirmed service dates. You can supply the original installation date and earlier replacement dates in an optional **[battery]** section in your existing connection.toml. Keep this section separate from **[snmp]** and restart Voltwatch after editing. Example values below are illustrative; enter only dates you know.

```toml
[battery]
original_install = "2020-03-15"
replacement_dates = ["2023-03-15"]
# Optional fallback only when neither a device interval nor history is available.
# interval_months = 36
```

The current replacement date from PowerPanel is included automatically. Duplicate dates count once. Enter consecutive known replacements when using historical intervals. A correction to PowerPanel's date does not automatically create a second replacement in the history. Date calculations use local calendar dates. Time-based suggestions are maintenance reminders, not a measurement of remaining capacity.

## Updating an installation

Close the desktop app and any console collector. Extract the changed source files into the existing Voltwatch folder and reopen it. The update contains no live configuration, credentials, database, virtual environment, or Git metadata. The local connection.toml and history.sqlite3 belong to the monitoring computer.
