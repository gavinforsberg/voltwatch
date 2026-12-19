# Voltwatch

Monitor an APC or CyberPower UPS from your desktop. Voltwatch records readings locally, tracks outages, and charts battery charge and estimated runtime. It samples once a minute while running and keeps up to 90 days of history.

## Download Voltwatch 1.2.0

Both downloads include Python and the monitoring libraries.

| System | Download | Install |
| --- | --- | --- |
| Windows 10/11 x64 | [Windows installer (.exe)](https://github.com/gavinforsberg/voltwatch/releases/download/v1.2.0/Voltwatch-Windows-x64-Setup.exe) | Run Setup, then open **Voltwatch** from Start. |
| macOS 12+ on Apple Silicon or Intel | [Universal Mac app (.zip)](https://github.com/gavinforsberg/voltwatch/releases/download/v1.2.0/Voltwatch-Mac-Universal.zip) | Expand the ZIP in Finder and drag **Voltwatch.app** into **Applications**. |

These builds are unsigned and the Mac app is not notarized. Your operating system may warn or block the first launch. See the [release notes](https://github.com/gavinforsberg/voltwatch/releases/tag/v1.2.0) and [SHA-256 checksums](https://github.com/gavinforsberg/voltwatch/releases/download/v1.2.0/SHA256SUMS.txt).

**Already running Voltwatch from a Windows source folder?** [Move your profile and history](SETUP.md#move-from-a-windows-source-folder) before starting live monitoring in the installed copy. Existing source installations still work.

## Connect your UPS

- **Windows with APC** — [Set up PowerChute Serial Shutdown](SETUP.md#connect-to-powerchute) for read-only SNMPv3 access.
- **Windows with CyberPower** — [Set up PowerPanel Business Local](CYBERPOWER.md) for read-only SNMPv3 access.
- **macOS** — Connect one supported UPS via a USB data cable and launch Voltwatch. The [Mac guide](MACOS.md) covers available readings and optional SNMP profiles.

The Windows app shows sample readings until you add a profile. Use **Show data folder** to find the example files. Keep your private `connection.toml` and history databases out of Git.

## Monitor in the background

Close the window to keep recording. Reopen Voltwatch from the Windows tray or the Mac Dock. Choose **Exit Voltwatch** on Windows or **Quit Voltwatch** on macOS to stop the app and its collector. Recording pauses during sleep and while signed out.

Select **Open full dashboard** for charts, event history, and CSV export. Under **Battery health**, compare runtime estimates at similar loads, review available self-test results, and check the [battery replacement schedule](BATTERY.md). A full charge alone cannot establish remaining battery life. Available measurements depend on the device and connection. Voltwatch only reads telemetry. Configure automatic shutdown in the operating system or vendor software.

## Run from source

Use Python 3.11 or newer with Tk. See the [Windows source setup](SETUP.md#run-from-source) or [Mac guide](MACOS.md#run-or-build-from-source). To try the dashboard with sample readings, run `python monitor.py --demo --open` from the checkout.

Install the SNMP dependencies with `python -m pip install -r requirements.txt`. Run `python -m unittest discover -s tests`, `ruff check .` and `ruff format --check .` for the development checks. See [Building the desktop downloads](BUILD.md) for packaging and installer tests.
