# Voltwatch

Voltwatch is a local desktop and browser monitor for APC Smart-UPS and CyberPower devices connected by USB to a computer running PowerChute Serial Shutdown or PowerPanel Business Local. Each vendor agent provides SNMP telemetry and manages shutdowns. Voltwatch records the readings locally in SQLite.

For a CyberPower USB installation, follow the [PowerPanel Business Local setup guide](CYBERPOWER.md).

## APC PowerChute on Windows

1. Install Python 3.11 or newer with Tk support. Download or clone this repository into a writable folder on the computer running PowerChute.
2. Verify that PowerChute shows readings from the UPS. In **SNMP Settings**, enable SNMPv3 and create a **Read** profile with **SHA256** authentication and **AES-128** privacy.
3. Copy `connection.example.toml` to `connection.toml`. Enter the profile's username and both passphrases. On the same computer, the usual SNMP endpoint is `127.0.0.1` on UDP port `161`. PowerChute's HTTPS dashboard uses a separate port.
4. Double-click **Install Desktop Shortcut.cmd**, then open **Voltwatch** from the desktop. Minimize the window to keep recording. Closing it stops the collector it started.

For APC predictive replacement dates, and automatic age-based estimates, see [APC predictive replacement](BATTERY.md#apc-predictive-replacement).

Select **Open full dashboard** for charts, self-test results, event history, and CSV export. Connection details, alternate launch commands, and troubleshooting are in the [setup guide](SETUP.md).

## CyberPower PowerPanel Business Local on Windows

Use a Voltwatch build that includes `cyberpower.py`, `connection.cyberpower.example.toml`, and the matching collector. If those files are missing, install the CyberPower-enabled build before configuring SNMP. These instructions cover a USB-connected UPS with PowerPanel Business **Local** and Voltwatch running on the same PC.

### Configure PowerPanel

1. Confirm that PowerPanel displays current UPS readings. Its local web console typically opens at `http://localhost:3052/local/login`.
2. Under **Settings → Network Configuration → SNMP Settings**, enable **SNMPv3**. Note the **SNMP Local Port**. It defaults to **UDP 161**. Port 3052 serves the web console.
3. Edit an **SNMPv3 Profile** using these settings and apply the changes.

| PowerPanel field | Setting |
| --- | --- |
| Name | `voltwatch`, or a username of 1–31 characters that you also set in Voltwatch |
| IP Address | `127.0.0.1` for polling from this PC |
| Authentication Protocol | **SHA** (SHA-1) |
| Authentication Key | A unique key **16–31 characters** long |
| Privacy Protocol | **AES** (AES-128) |
| Privacy Key | A second, distinct key **16–31 characters** long |
| Access Type, if available | **Read Only** |

Two independently generated 20-character alphanumeric keys meet the length requirement and are easy to quote in TOML. Enter the raw key values into PowerPanel.

### Connect Voltwatch

1. Install Python 3.11 or newer with Tk support. In the Voltwatch folder, copy `connection.cyberpower.example.toml` to `connection.toml` for a new installation. For an existing installation, edit the existing `[snmp]` section and keep one entry per key.
2. Match the profile settings below. Replace both placeholders with the keys you saved in PowerPanel, retaining the straight quotes in TOML. Set `port` to the SNMP Local Port you verified above.

```toml
[snmp]
vendor = "cyberpower"
host = "127.0.0.1"
port = 161
version = "3"
user = "voltwatch"
auth_protocol = "SHA1"
auth_password = 'YOUR_AUTHENTICATION_KEY'
privacy_password = 'YOUR_PRIVACY_KEY'
```

3. Double-click **Install Desktop Shortcut.cmd** after saving the config. It installs the live-monitor dependencies. Launch **Voltwatch**, open the full dashboard, and select **Connection**. Confirm it shows **PowerPanel Business Local**, then compare the latest charge and input voltage with PowerPanel. Restart Voltwatch after changing the config.

If the dashboard shows **Demo mode**, check that the file beside `monitor.py` is named exactly `connection.toml`. For a timeout, check the profile IP, username, both keys, and the UDP listener. On Windows, `Get-NetUDPEndpoint -LocalPort 161` shows which process owns the default port. Use the configured port if it differs. Keep the live configuration and battery history out of commits.

PowerPanel documents these fields in the *PowerPanel Business User’s Manual*, under **Local – SNMP Settings**. [CyberPower manuals and downloads](https://www.cyberpower.com/global/en/product/sku/powerpanel_business_for_windows#downloads)

## Try the dashboard with sample readings

From a fresh checkout without a connection.toml file, run the following using Python 3.11 or newer.

```sh
python monitor.py --open
```

The dashboard opens at http://127.0.0.1:8765 and displays **Demo mode**. A configured live monitor reports collection errors if PowerChute becomes unreachable.

## Assess battery health

Compare runtime estimates at similar loads and charge levels over time. Review self-test results, the replacement indicator, battery voltage, and internal temperature alongside those trends. Available fields depend on UPS model and firmware. A full charge reading alone cannot establish remaining battery life.

The collector samples approximately every minute while running and retains up to 90 days in `history.sqlite3`. The event log shows changes observed between samples. Keep the live configuration and history in your local installation.
