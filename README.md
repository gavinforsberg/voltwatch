# Voltwatch

Monitor an APC or CyberPower UPS from your desktop. Voltwatch records readings locally, tracks outages, and charts battery charge and estimated runtime. It keeps 90 days of one-minute readings. With local APC PowerChute, Voltwatch also checks the power source every second. You can [import a PowerChute event log](SETUP.md#recover-short-apc-transfers) to recover missed transfers and other UPS activity.

[![Latest release](https://img.shields.io/github/v/release/gavinforsberg/voltwatch)](https://github.com/gavinforsberg/voltwatch/releases/latest)
[![Build and tests](https://github.com/gavinforsberg/voltwatch/actions/workflows/checks.yml/badge.svg)](https://github.com/gavinforsberg/voltwatch/actions/workflows/checks.yml)
[![License](https://img.shields.io/badge/license-MIT-037c61)](LICENSE)
[![Platforms](https://img.shields.io/badge/platform-Windows%20%7C%20macOS-3167ed)](#install)

## Install

| Voltwatch 1.5.0 | Download | Installation |
| --- | --- | --- |
| Windows 10/11 x64 | [Windows installer (.exe)](https://github.com/gavinforsberg/voltwatch/releases/download/v1.5.0/Voltwatch-Windows-x64-Setup.exe) | Run Setup, then open **Voltwatch** from Start. |
| macOS (1.4.0) 12+ on Apple Silicon or Intel | [Universal Mac app (.zip)](https://github.com/gavinforsberg/voltwatch/releases/download/v1.4.0/Voltwatch-Mac-Universal.zip) | Expand the ZIP in Finder and drag **Voltwatch.app** into **Applications**. |

**Windows updates** · Choose **Desktop window → Check for Updates** in Voltwatch 1.5.0 or later. The app checks GitHub only on request. Confirm the download, then choose **Exit Voltwatch** from the tray when prompted. The updater verifies the signed release manifest and the download’s SHA-256 hash before starting Windows Setup. Older versions need a manual download first.

Both downloads include Python and the monitoring libraries. These builds are unsigned and the Mac app is not notarized. Your operating system may warn or block the first launch. See the [release notes](https://github.com/gavinforsberg/voltwatch/releases/tag/v1.5.0) and [SHA-256 checksums](https://github.com/gavinforsberg/voltwatch/releases/download/v1.5.0/SHA256SUMS.txt).

**Already running Voltwatch from a Windows source folder?** [Move your profile and history](SETUP.md#move-from-a-windows-source-folder) before starting live monitoring in the installed copy. Existing source installations still work.

## Connect your UPS

Choose **Connection Setup** in the desktop window. On Windows, setup opens automatically when you first launch without a profile. Choose **Use demo** if you want to explore with sample data.

**Have a working connection.toml?** Choose **Import profile…** and select that file. Check the host and port, choose **Test Connection** to confirm a live reading, then **Save & Connect**. The desktop restarts its own monitor automatically. If you run the monitor separately, restart that process after saving.

For a new connection, choose the source that reads your UPS.

- **Windows with APC** — [Set up PowerChute Serial Shutdown](SETUP.md#connect-to-powerchute) for read-only SNMPv3 access.
- **Windows with CyberPower** — [Set up PowerPanel Business Local](CYBERPOWER.md) for read-only SNMPv3 access.
- **macOS** — Connect one supported UPS via a USB data cable and launch Voltwatch. The [Mac guide](MACOS.md) covers available readings and optional SNMP profiles.

Passphrases stay in the desktop app and local profile. The dashboard is read-only. Use **Show data folder** to locate your profile and databases. Keep these private files out of Git.

## Monitor in the background

Close the window to keep recording. Reopen Voltwatch from the Windows tray or the Mac Dock. Choose **Exit Voltwatch** on Windows or **Quit Voltwatch** on macOS to stop the app and its collector. Recording pauses during sleep and while signed out.

Choose **Event log** in the desktop app for a chronological list of power changes, voltage regulation, green mode, tests, communication and battery alerts. Filter up to 90 days by category or time and choose **Export events** to save the results. **Outage history** groups battery readings into incidents with durations and available measurements.

**Upgrading from 1.3.1?** Exit Voltwatch before installing. Existing readings and transfers appear in the new log automatically. [Import the full PowerChute export](SETUP.md#recover-short-apc-transfers) again to include older events that the previous release did not store.

Select **Open full dashboard** for charts, event history, and CSV export. Under **Battery health**, compare runtime estimates at similar loads, review available self-test results, and check the [battery replacement schedule](BATTERY.md). A full charge alone cannot establish remaining battery life. Available measurements depend on the device and connection. Voltwatch only reads telemetry. Configure automatic shutdown in the operating system or vendor software.

## Development

See [Windows update signing](updates/README.md) before publishing a release.

### Run from source

Use Python 3.11 or newer with Tk. See the [Windows source setup](SETUP.md#run-from-source) or [Mac guide](MACOS.md#run-or-build-from-source). To try the dashboard with sample readings, run `python monitor.py --demo --open` from the checkout.

Install the SNMP dependencies with `python -m pip install -r requirements.txt`. Run `python -m unittest discover -s tests`, `ruff check .` and `ruff format --check .` for the development checks. See [Building the desktop downloads](BUILD.md) for packaging and installer tests.

## License

Voltwatch is available under the [MIT License](LICENSE).
