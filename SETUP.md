# Windows setup

## Install Voltwatch

Run the [Windows x64 installer](https://github.com/gavinforsberg/voltwatch/releases/download/v1.3.1/Voltwatch-Windows-x64-Setup.exe) and open **Voltwatch** from Start. Setup installs the app for your account under `%LOCALAPPDATA%\Programs\Voltwatch`. Python and the SNMP libraries are included.

If you see **Demo mode**, the readings are simulated. Open **Connection Setup** in the desktop window to connect your UPS.

- **Already have a working profile?** Choose **Import profile…**, select the old `connection.toml` and review the settings. Choose **Test Connection**, then **Save & Connect**. To bring over past readings too, follow [Move from a Windows source folder](#move-from-a-windows-source-folder).
- **Setting up for the first time?** Follow [APC PowerChute](#connect-to-powerchute) or [CyberPower PowerPanel](CYBERPOWER.md). The vendor software reads the UPS over USB. Voltwatch requests readings from that software over SNMP.

**Test Connection** requests a live reading without changing the active profile. **Save & Connect** tests the settings if needed and applies them to the monitor started by the desktop app. If you launched the monitor separately in a console, restart that process after saving.

**Show data folder** opens `%LOCALAPPDATA%\Voltwatch`. The saved `connection.toml` contains your SNMP credentials in plain text. Keep it private along with the logs and history.

## Move from a Windows source folder

1. If the old copy starts at sign-in, clear **Start at sign-in** in that copy. Choose **Exit Voltwatch** in the tray and stop any separate collector running in a console. Closing the window alone leaves the collector running.
2. Install the new app and launch it from Start. To keep your old history, choose **Show data folder** and then **Exit Voltwatch**. Copy `history.sqlite3` from the old source folder into the new data folder and reopen the app. Keep the original as a backup. If the destination already has a history database, back it up before replacing it. Voltwatch does not merge databases.
3. Choose **Connection Setup → Import profile…** and select the old `connection.toml`. Import can bring over battery planning settings, but history stays in its separate database.
4. Review the connection details. Choose **Test Connection**, then **Save & Connect**. Confirm the model and live readings, then check **Outage history**. Enable **Start at sign-in** on this copy if desired.

Future installer updates reuse this data folder. Exit the app before updating. Uninstalling leaves the data folder in place, including any saved SNMP credentials. Remove it yourself only when you no longer need the data.

## Connect to PowerChute

1. Confirm that PowerChute Serial Shutdown displays current UPS readings. Under **SNMP Settings**, enable **SNMPv3 access** and choose **Add Profile**. If a read-only profile already works, reuse its settings.
2. For a new profile, use a username such as `voltwatch`, **SHA-256** authentication, **AES-128** privacy and **Read** access. Choose two separate passphrases accepted by PowerChute, each at least eight characters long. Apply the settings.
3. In the Voltwatch desktop window, open **Connection Setup** and select **APC PowerChute**. For PowerChute on the same computer, use host `127.0.0.1` and the SNMP UDP port, usually `161`. Port `6547` serves the PowerChute web console.
4. Select **SNMPv3** and **SHA256** to match the profile above. Enter the username and both passphrases exactly as entered in PowerChute, without adding quotation marks. Voltwatch uses AES-128 privacy.
5. Select **Test Connection** and confirm the live UPS reading. Choose **Save & Connect**. Under **Open full dashboard → Connection**, verify the source and compare readings with PowerChute.

For older agents limited to SNMPv1, restrict a read-only profile to `127.0.0.1`. In **Connection Setup**, select **SNMPv1** and enter its community string. SNMPv1 sends that string unencrypted.

## Background recording

Click **X** to hide the window and keep recording. Click the tray icon near the clock to reopen the window, or right-click it for **Open dashboard** or **Exit Voltwatch**. Enable **Start at sign-in** for automatic recording. Recording continues with the screen locked while the computer is awake.

The desktop connects to an existing Voltwatch monitor if one is running. Stop a separately started monitor in its original console. The dashboard defaults to http://127.0.0.1:8765. The app and collector honor `VOLTWATCH_PORT`. Startup errors appear in `desktop-startup.log` and unexpected collection errors in `voltwatch.log`.

## Run from source

Install Python 3.11 or newer with Tk and extract or clone the repository into a writable folder. From that folder, run `python -m pip install -r requirements.txt` and `python desktop.pyw` with the same interpreter. Choose **Connection Setup** to create or import your profile. This installation keeps `connection.toml` and `history.sqlite3` beside `monitor.py`. Double-click **Install Desktop Shortcut.cmd** to create a shortcut.

For the browser dashboard alone, double-click **Start Voltwatch.cmd** or run `python .\start.py` from PowerShell. Keep the console open to continue recording.

## Recover short APC transfers

With PowerChute on this computer (`127.0.0.1` or `localhost`), Voltwatch checks the APC power source about once a second after the first successful reading. Keep Voltwatch running in the tray. To verify the checks, open the dashboard and look for **Connection → APC status check → Active**. A transfer can still fall between checks, go unreported by the SNMP agent, or occur while the computer is asleep. Remote SNMP, PowerPanel, and direct macOS USB retain their one-minute interval.

1. In PowerChute Serial Shutdown, open **View Event Log** and choose **Export**. If you already have a current `EventLog.txt`, use that file. The usual location is `C:\Program Files\APC\PowerChute Serial Shutdown\agent`.
2. In the Voltwatch desktop window with your APC profile active, choose **Import PowerChute log…** and select the export for this UPS. If you started a separate dashboard server, stop it and restart the desktop app first.
3. Open or refresh **Outage history**. Check the source and duration under each transfer. A dash means that no telemetry reading was available.

Use an English export with month/day/year dates and 24-hour times, up to 8 MiB. Import on a computer in the same time zone as PowerChute. Voltwatch stores only paired **On Battery** and **No Longer On Battery** times from the past 90 days. Reimporting the same file skips duplicates. When readings overlap, the log supplies the times and minute samples supply any measured charge, load, and runtime. Keep the original export private.

## Read the battery history

Use **Battery health** to review the last self-test and date, replacement indicator, battery voltage, internal temperature and recorded replacement date. Each field depends on model and firmware support. Check the recorded battery date after replacing a battery.

Chart and CSV ranges end at the current time. CSV timestamps are Unix seconds. Charts, CSV and **Event log** use the one-minute readings. **Outage history** also shows short APC transfers from the status checks and imported logs. A stale-data banner identifies an interrupted connection.

[Schneider Electric PowerChute Serial Shutdown Agent User Guide](https://resource.fs.com/mall/resource/powerchute-serial-shutdown-installation-guide.pdf)
