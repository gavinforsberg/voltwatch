# Monitor a CyberPower USB UPS

If PowerPanel and Voltwatch already worked together, choose **Connection Setup → Import profile…** in the desktop app. Select your previous `connection.toml`, review the settings, then choose **Test Connection** and **Save & Connect**. See [Move from a Windows source folder](SETUP.md#move-from-a-windows-source-folder) to transfer history separately.

## Configure PowerPanel

1. Connect the UPS to the computer by USB and confirm that PowerPanel Business Local displays current readings. Its local web console typically opens at `http://localhost:3052/local/login`.
2. Under **Settings → Network Configuration → SNMP Settings**, enable **SNMPv3**. Note the **SNMP Local Port**. It defaults to **UDP 161**. Port 3052 serves the web console.
3. Create or edit an **SNMPv3 Profile** using these settings and apply the changes.

| PowerPanel field | Setting |
| --- | --- |
| Name | `voltwatch`, or a username of 1–31 characters that you also set in Voltwatch |
| IP Address | `127.0.0.1` for polling from this PC |
| Authentication Protocol | **SHA** (SHA-1) |
| Authentication Key | A unique key **16–31 characters** long |
| Privacy Protocol | **AES** (AES-128) |
| Privacy Key | A second, distinct key **16–31 characters** long |
| Access Type, if available | **Read Only** |

For new profiles, two independently generated 20-character alphanumeric keys work well. Enter the actual keys in PowerPanel and Voltwatch without adding quotation marks.

## Connect Voltwatch

1. [Install Voltwatch](SETUP.md#install-voltwatch), launch the desktop app and open **Connection Setup**. Select **CyberPower PowerPanel**.
2. If PowerPanel runs on this computer, use host `127.0.0.1`. Enter the **SNMP Local Port** from PowerPanel.
3. Choose **SNMPv3** and **SHA1** to match PowerPanel's **SHA** option. Enter the profile name as the username, the authentication key as the authentication passphrase and the privacy key as the privacy passphrase. Voltwatch uses AES-128 privacy.
4. Choose **Test Connection** to request a live reading. Select **Save & Connect** to apply the profile. The desktop app updates its own monitor automatically. If you launched the monitor separately from a console, restart it there.
5. Choose **Open full dashboard → Connection**. Confirm the source is **PowerPanel Business Local** and compare the latest charge and input voltage with PowerPanel.

For a timeout, check the profile IP, username, both keys and the SNMP port. On Windows, run `Get-NetUDPEndpoint -LocalPort 161` in PowerShell to check for a listener. Substitute the configured UDP port if it differs. A listener can still time out if PowerPanel rejects the credentials.

Keep the live profile and history private. For a manual configuration example, see [connection.cyberpower.example.toml](connection.cyberpower.example.toml).

## References

- [PowerPanel Business User’s Manual](https://www.cyberpower.com/global/en/product/sku/powerpanel_business_for_windows#downloads), section 3.4.2.3, Local – SNMP Settings
- [CyberPower CPS-MIB](https://github.com/librenms/librenms/blob/master/mibs/cyberpower/CPS-MIB)
