# Voltwatch on macOS

## Install

1. Open **Apple menu → About This Mac**. If you see **Chip** with an Apple M-series name, download the **arm64** ZIP. If you see **Processor** with Intel, download **x86_64**. Both builds target macOS 12 and later and include the Python runtime, Tk, and SNMP libraries.
2. Expand the ZIP in Finder and move **Voltwatch.app** to **Applications**. When updating, quit the old copy first.
3. Connect the UPS to the Mac with its USB data cable and launch **Voltwatch**. These builds are unsigned. If macOS blocks the first launch, review the app under **System Settings → Privacy & Security**. On older versions use **System Preferences → Security & Privacy**. [Apple’s guidance on opening downloaded apps](https://support.apple.com/102445)
4. Look for **macOS USB monitor** and the last reading time. Select **Open full dashboard** for charts, CSV export, and events. **Outage history** shows observed periods on battery.

Closing the window keeps recording in the background. Click the Dock icon to reopen. Choose **Quit Voltwatch** or press Command-Q to stop a collector started by the app. To launch automatically, add Voltwatch to **System Settings → General → Login Items → Open at Login**. Recording requires the Mac to be awake and signed in.

## USB readings

Voltwatch uses Apple's IOKit power-source API. It selects one external UPS and ignores the MacBook battery. If several UPS units are detected, connect one at a time. If the UPS is absent, the app displays a connection message and tries again each minute. Check that macOS recognizes it with `pmset -g ps` in Terminal.

Charge, power source, charging status, health, voltage, temperature, and serial number depend on what macOS reports. Use a compatible SNMP agent for vendor self-test results and predictive replacement dates. Estimated runtime is shown only while discharging. A dash means a value is unavailable. Short events between samples can be missed. The app reads telemetry only. Configure automatic shutdown in macOS or your UPS management software.

## Data, battery planning, and SNMP

Select **Show data folder** or use Finder's **Go → Go to Folder** with `~/Library/Application Support/Voltwatch`. The app keeps settings, logs, and history there across updates. Direct USB uses `usb-history.sqlite3`. SNMP uses `history.sqlite3`.

For optional battery planning, put a `[battery]` section in `connection.toml` in that folder, then quit and relaunch. See [battery planning](BATTERY.md) for supported dates and service intervals. Native USB monitoring works without a configuration file.

To monitor a reachable APC PowerChute or CyberPower PowerPanel agent, use the matching [APC](connection.example.toml) or [CyberPower](connection.cyberpower.example.toml) example as `connection.toml`. Set the agent host, UDP port, and credentials. For an agent on another computer, use its address and allow read access from the Mac's address in the agent profile. The loopback address targets the Mac itself. A configured `[snmp]` section selects SNMP. Remove that section to return to native USB. Quit and relaunch after changes. Keep credentials and databases local.

## Run or build from source

With Python 3.11 or newer and Tk, run `python3 desktop.pyw` from the checkout. For SNMP install `requirements.txt` in that interpreter first. The browser-only entry point is `python3 start.py`. Use `python3 monitor.py --demo --open` for simulated data. The profile in Application Support takes priority over a legacy source-folder profile.

To package the app, use Python 3.12 or newer with pip and the `zstd` command. Run `python3 build_macos.py arm64` or `python3 build_macos.py x86_64`. The builder downloads a checksum-verified [Python standalone runtime](https://github.com/astral-sh/python-build-standalone), includes its license files, installs target-specific wheels, and writes the app ZIP to `dist/`. It uses an explicit list of application files.
