# Voltwatch on macOS

## Install

1. Download [Voltwatch for Mac (.zip)](https://github.com/gavinforsberg/voltwatch/releases/download/v1.4.0/Voltwatch-Mac-Universal.zip). One app supports both Apple Silicon and Intel on macOS 12 or later. It includes Python, Tk, and the SNMP libraries.
2. Expand the ZIP in Finder and move **Voltwatch.app** to **Applications**. When updating, quit the old copy first.
3. Connect the UPS to the Mac with its USB data cable and launch **Voltwatch**. The app is unsigned and has not been notarized by Apple. If macOS blocks the first launch, review the app under **System Settings → Privacy & Security**. On older versions use **System Preferences → Security & Privacy**. [Apple’s guidance on opening downloaded apps](https://support.apple.com/102445)
4. Look for **macOS USB monitor** and the last reading time. Select **Open full dashboard** for charts and readings. **Event log** shows up to 90 days of activity with filters and CSV export. Direct USB records the power and battery states available from macOS and changes in communication. **Outage history** shows observed periods on battery.

Closing the window keeps recording in the background. Click the Dock icon to reopen. Choose **Quit Voltwatch** or press Command-Q to stop a collector started by the app. To launch automatically, add Voltwatch to **System Settings → General → Login Items → Open at Login**. Recording requires the Mac to be awake and signed in.

## Connection Setup

With no saved SNMP profile, Voltwatch automatically looks for a USB UPS on the Mac. Open **Connection Setup** in the desktop window to test the connection, switch sources or import a profile.

- **Direct USB** — Choose **macOS USB** with one supported UPS connected. No username, password or vendor software is required.
- **Existing profile** — Choose **Import profile…** and select a trusted `connection.toml`. Review the settings, especially the host. Import can bring over battery planning settings. History stays in a separate database.
- **SNMP** — Choose **APC PowerChute** or **CyberPower PowerPanel**. Enter the agent's host, SNMP UDP port (typically `161`), username and both passphrases. Match the agent's authentication setting. The [PowerChute guide](SETUP.md#connect-to-powerchute) uses **SHA256** and the [PowerPanel guide](CYBERPOWER.md) uses **SHA1**. Both use AES-128 privacy.

For a UPS attached to another computer, use that computer's address as the host and grant the Mac's IP address read access in the agent profile. A host of `127.0.0.1` points to the Mac itself.

Choose **Test Connection** to request a live reading. Choose **Save & Connect** to apply the settings to the desktop app's monitor. If you launched a monitor separately in Terminal, restart that process after saving. To return to direct USB monitoring, select **macOS USB** and save with the UPS connected.

## USB readings

Voltwatch uses Apple's IOKit power-source API. It selects one external UPS and ignores the MacBook battery. If several UPS units are detected, connect one at a time. If the UPS is absent, the app displays a connection message and tries again each minute. Check that macOS recognizes it with `pmset -g ps` in Terminal.

Charge, power source, charging status, health, voltage, temperature, and serial number depend on what macOS reports. Use a compatible SNMP agent for vendor self-test results and predictive replacement dates. Estimated runtime is shown only while discharging. A dash means a value is unavailable. Short events between samples can be missed. The app reads telemetry only. Configure automatic shutdown in macOS or your UPS management software.

## Data and battery planning

Select **Show data folder** or use Finder's **Go → Go to Folder** with `~/Library/Application Support/Voltwatch`. The app keeps settings, logs, and history there across updates. Direct USB uses `usb-history.sqlite3`. SNMP uses `history.sqlite3`.

For optional battery planning, put a `[battery]` section in `connection.toml` in that folder, then quit and relaunch. See [battery planning](BATTERY.md) for supported dates and service intervals. Native USB monitoring works without a configuration file.

The saved SNMP profile contains credentials in plain text. Keep `connection.toml` and the history databases private.

## Run or build from source

With Python 3.11 or newer and Tk, run `python3 desktop.pyw` from the checkout. For SNMP install `requirements.txt` in that interpreter first. The browser-only entry point is `python3 start.py`. Use `python3 monitor.py --demo --open` for simulated data. The profile in Application Support takes priority over a legacy source-folder profile.

See [Building the desktop downloads](BUILD.md) to package one universal app for both processors.
