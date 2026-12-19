# Monitor a CyberPower USB UPS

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

1. [Install Voltwatch](SETUP.md#install-voltwatch), launch the app and choose **Show data folder**. In that folder, copy `connection.cyberpower.example.toml` to `connection.toml` for a new installation. For an existing installation, edit the existing `[snmp]` section and keep one entry per key.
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

3. Save the file, choose **Exit Voltwatch** in the tray and reopen **Voltwatch** from Start. Then open the full dashboard, and select **Connection**. Confirm it shows **PowerPanel Business Local**, then compare the latest charge and input voltage with PowerPanel. Restart Voltwatch after changing the config.

If the dashboard shows **Demo mode**, check that the file in `%LOCALAPPDATA%\Voltwatch` is named exactly `connection.toml`. If you [run from source](SETUP.md#run-from-source), the file belongs beside `monitor.py` instead. For a timeout, check the profile IP, username, both keys, and the UDP listener. On Windows, `Get-NetUDPEndpoint -LocalPort 161` shows which process owns the default port. Use the configured port if it differs. Keep the live configuration and battery history out of commits.

PowerPanel documents these fields in the *PowerPanel Business User’s Manual*, under **Local – SNMP Settings**. [CyberPower manuals and downloads](https://www.cyberpower.com/global/en/product/sku/powerpanel_business_for_windows#downloads)

References: CyberPower PowerPanel Business User's Manual, section 3.4.2.3, Local – SNMP Settings, and CyberPower CPS-MIB.

https://www.cyberpower.com/global/en/product/sku/powerpanel_business_for_windows#downloads
https://github.com/librenms/librenms/blob/master/mibs/cyberpower/CPS-MIB
