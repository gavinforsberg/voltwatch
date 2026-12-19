# Windows setup

## Install Voltwatch

Run the [Windows x64 installer](https://github.com/gavinforsberg/voltwatch/releases/download/v1.2.0/Voltwatch-Windows-x64-Setup.exe) and open **Voltwatch** from Start. Setup installs the app for your account under `%LOCALAPPDATA%\Programs\Voltwatch`. Python and the SNMP libraries are included.

Choose **Show data folder** to open `%LOCALAPPDATA%\Voltwatch`. This folder holds your connection profile, example files, logs and history. Until you add `connection.toml`, the Windows app displays **Demo mode** with sample readings.

For a new installation, follow [APC PowerChute](#connect-to-powerchute) below or [CyberPower PowerPanel](CYBERPOWER.md). The vendor software communicates with the USB device. Voltwatch reads the vendor's local SNMP agent.

## Move from a Windows source folder

1. If the old app starts at sign-in, clear **Start at sign-in** in that copy. Choose **Exit Voltwatch** in the tray, then stop any separate collector running in a console. Closing the window alone leaves the collector running.
2. Install the new app and use **Show data folder**. Choose **Exit Voltwatch** again before copying files.
3. Copy `connection.toml` and, if present, `history.sqlite3` from your existing Voltwatch folder into `%LOCALAPPDATA%\Voltwatch`. Keep the originals as a backup. If you already have live files in the destination, back them up first. Voltwatch does not merge databases.
4. Open **Voltwatch** from Start. Check the model, live readings and history. Enable **Start at sign-in** on this copy if desired.

Future installer updates reuse this data folder. Exit the app before updating. Uninstalling leaves the data folder in place, including any saved SNMP credentials. Remove it yourself only when you no longer need the data.

## Connect to PowerChute

1. Confirm that PowerChute Serial Shutdown displays current UPS readings. Under **SNMP Settings**, enable **SNMPv3 access** and choose **Add Profile**.
2. Use a username such as `voltwatch`, **SHA-256** authentication, **AES-128** privacy and **Read** access. Choose two separate passphrases accepted by PowerChute. Apply the settings.
3. In the Voltwatch data folder, copy `connection.example.toml` to `connection.toml`. Enter the same username and passphrases, keeping the quotes in TOML. The usual local SNMP endpoint is `127.0.0.1` on UDP port `161`. The PowerChute web console uses a different port.
4. Exit and reopen Voltwatch. Choose **Open full dashboard → Connection** to check the source and compare the live readings with PowerChute.

For older agents limited to SNMPv1, restrict a read-only profile to `127.0.0.1`. Set `version = "1"` and add the matching `community` in the existing `[snmp]` section. SNMPv1 does not encrypt the community string.

## Background recording

Click **X** to hide the window and keep recording. Click the tray icon near the clock to reopen the window, or right-click it for **Open dashboard** or **Exit Voltwatch**. Enable **Start at sign-in** for automatic recording. Recording continues with the screen locked while the computer is awake.

The desktop connects to an existing Voltwatch monitor if one is running. Stop a separately started monitor in its original console. The dashboard defaults to http://127.0.0.1:8765. The app and collector honor `VOLTWATCH_PORT`. Startup errors appear in `desktop-startup.log` and unexpected collection errors in `voltwatch.log`.

## Run from source

Install Python 3.11 or newer with Tk and extract or clone the repository into a writable folder. For this installation, keep `connection.toml` and `history.sqlite3` beside `monitor.py`. Configure your profile first, then double-click **Install Desktop Shortcut.cmd**. The launcher creates a local Python environment and installs SNMP dependencies for live use.

For the browser dashboard alone, double-click **Start Voltwatch.cmd** or run `python .\start.py` from PowerShell. Keep the console open to continue recording.

## Read the battery history

Use **Battery health** to review the last self-test and date, replacement indicator, battery voltage, internal temperature and recorded replacement date. Each field depends on model and firmware support. Check the recorded battery date after replacing a battery.

Chart and CSV ranges end at the current time. CSV timestamps are Unix seconds. The event log lists transitions between sampled readings, so events shorter than a collection interval can be missed. A stale-data banner identifies an interrupted connection.

[Schneider Electric PowerChute Serial Shutdown Agent User Guide](https://resource.fs.com/mall/resource/powerchute-serial-shutdown-installation-guide.pdf)
