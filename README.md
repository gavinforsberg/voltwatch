# Voltwatch

Voltwatch monitors APC and CyberPower UPS units on Windows and macOS. It records readings locally, tracks outages, and provides a desktop window and browser dashboard.

## macOS

Download the **Apple Silicon** or **Intel** build for macOS 12 or later. Unzip it, drag **Voltwatch.app** to Applications, connect one UPS with a USB data cable, and open Voltwatch. The app includes Python and reads UPS telemetry exposed by macOS. It can also monitor an existing SNMP agent.

Close the window to keep recording. Click the Dock icon to reopen it, or use **Quit Voltwatch** to stop. See the [Mac guide](MACOS.md) for installation, available fields, SNMP profiles, and building from source.

## CyberPower PowerPanel on Windows

Follow the [PowerPanel Business Local setup guide](CYBERPOWER.md).

## APC PowerChute on Windows

1. Install Python 3.11 or newer with Tk support. Download or clone this repository into a writable folder on the computer running PowerChute.
2. Verify that PowerChute shows readings from the UPS. In **SNMP Settings**, enable SNMPv3 and create a **Read** profile with **SHA256** authentication and **AES-128** privacy.
3. Copy `connection.example.toml` to `connection.toml`. Enter the profile's username and both passphrases. On the same computer, the usual SNMP endpoint is `127.0.0.1` on UDP port `161`. PowerChute's HTTPS dashboard uses a separate port.
4. Double-click **Install Desktop Shortcut.cmd**, then open **Voltwatch** from the desktop. Close the window to keep recording in the Windows system tray. Enable **Start at sign-in** for automatic startup. Choose **Exit Voltwatch** to stop the desktop collector.

For APC predictive replacement dates, and automatic age-based estimates, see [APC predictive replacement](BATTERY.md#apc-predictive-replacement).

Select **Open full dashboard** for charts, self-test results, event history, and CSV export. Connection details, alternate launch commands, and troubleshooting are in the [setup guide](SETUP.md).

## Try the dashboard with sample readings

From the source folder, run this command with Python 3.11 or newer to select demo mode explicitly.

```sh
python monitor.py --demo --open
```

The dashboard opens at http://127.0.0.1:8765 and displays **Demo mode**. A configured live monitor reports collection errors if PowerChute becomes unreachable.

## Assess battery health

Compare runtime estimates at similar loads and charge levels over time. Review self-test results, the replacement indicator, battery voltage, and internal temperature alongside those trends. Available fields depend on UPS model and firmware. A full charge reading alone cannot establish remaining battery life.

The collector samples approximately every minute while running and retains up to 90 days in `history.sqlite3` for SNMP or `usb-history.sqlite3` for Mac USB. The event log shows changes observed between samples. Keep the live configuration and history in your local installation.

## Development checks

Run `python -m unittest discover -s tests` from the repository root. Install the normal SNMP requirements to include polling tests. Run `ruff check .` and `ruff format --check .` for Python style checks.
