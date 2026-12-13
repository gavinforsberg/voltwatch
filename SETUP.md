# Voltwatch for a USB-connected Smart-UPS

Run Voltwatch on the computer attached to the UPS. PowerChute Serial Shutdown reads the USB device and answers local SNMP queries. Voltwatch stores a sample approximately every minute while its launcher is running. The web dashboard opens at http://127.0.0.1:8765.

## Windows desktop app

Extract the update into the folder holding your working connection.toml. Double-click **Install Desktop Shortcut.cmd** once. Then open **Voltwatch** from your Windows desktop. The shortcut uses your installed Python environment and the local configuration and history in that folder. Keep the folder in place.

The desktop window shows current readings. **Open full dashboard** opens history, diagnostics, events, and CSV export in your browser. On Windows, click **X** to hide the desktop window and keep recording. Click the Voltwatch icon near the clock (check the hidden icons arrow) or use the desktop shortcut to reopen the window. Right-click the icon for **Open dashboard** or **Exit Voltwatch**. Exit stops the collector started by this window. Use Exit before applying updates.

Select **Start at sign-in** to launch quietly in the tray when you sign into Windows. Clear it to disable automatic startup. The setting applies to your Windows account and uses the current installation path. Recording continues with the screen locked while the computer is awake. Sleep, shutdown, and signing out interrupt collection.

If a monitor was already running in PowerShell, the window connects to it and leaves its lifecycle with PowerShell.

## Connect to PowerChute

1. Extract the entire ZIP into a writable folder in your personal account. Install Python 3.11 or newer if needed.
2. Open your installed PowerChute Serial Shutdown Agent and confirm it shows current UPS readings. In **SNMP Settings**, select **Enable SNMPv3 access** and **Add Profile**.
3. Enter a username such as `voltwatch`, choose **SHA-256** authentication and **AES-128** privacy, and enter the two passphrases. Set **Access Type** to **Read** and apply.
4. Copy `connection.example.toml` to `connection.toml` in the extracted folder. Enter the same username and passphrases. Use the local PowerChute agent address and UDP port (defaults 127.0.0.1 and 161). Keep this file private.
5. On Windows, double-click **Start Voltwatch.cmd**. Alternatively, run `python3 .\start.py` from PowerShell in this folder. The launcher prints the selected interpreter and the step that failed if startup stops. It creates a Python environment and installs the SNMP libraries on the first live run. Keep the window open while collecting history. Close the window to stop Voltwatch.

On Linux or macOS, use the following from the extracted folder.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python monitor.py --open
```

The dashboard displays **Local monitor** in live mode. With no connection.toml it opens in **Demo mode** with generated sample readings. Live connection failures appear on screen. Verify the credentials, access type, SNMP port and PowerChute's own USB status if collection fails. Restart Voltwatch after editing the file.

If your PowerChute version only offers compatible access through SNMPv1, configure a Read profile restricted to NMS 127.0.0.1. In connection.toml set version to "1" and add a community field containing that profile's community name.

## Read the battery history

Use **Battery health** to review the last reported self-test, test date, replacement indicator, battery bus voltage, internal temperature and recorded replacement date. Each field depends on model and firmware support. The date of replacement is maintained in PowerChute and can be incorrect if a battery change was never recorded.

Track estimated runtime at similar loads and charge levels across weeks. A full charge alone gives no measurement of the battery's remaining capacity or service life. Voltwatch issues GET queries only. Tests and shutdown settings stay under PowerChute's control.

History stays in history.sqlite3 in the extracted folder for up to 90 days. Chart and CSV ranges end at the current time. CSV timestamps are Unix seconds. The event log lists transitions between sampled readings, so events shorter than a collection interval can be missed. A stale-data banner identifies an interrupted connection.

Reference: Schneider Electric, PowerChute Serial Shutdown Agent User Guide, SNMP Settings and SNMP Data Points.
https://resource.fs.com/mall/resource/powerchute-serial-shutdown-installation-guide.pdf

The desktop shortcut and collector both read the optional `VOLTWATCH_PORT` environment variable for the dashboard port. The standalone collector also accepts `--port`. Startup errors appear in `desktop-startup.log`. Unexpected collection errors are recorded in `voltwatch.log` with two rotating backups.
