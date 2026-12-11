# Monitor a CyberPower USB UPS

Install this complete Voltwatch build on the computer running PowerPanel Business Local. Each computer has its own configuration and history. The dashboard polls PowerPanel and PowerPanel keeps managing the UPS over USB.

1. Confirm the CP1000AVRLCDa shows current readings in PowerPanel Business Local at http://localhost:3052/local/login.
2. Open **Settings → Network Configuration → SNMP Settings** in Local. Enable **SNMPv3** and note the **SNMP Local Port** (default UDP 161).
3. Edit an SNMPv3 profile. Use the name **voltwatch**, permitted IP **127.0.0.1**, authentication **SHA** (SHA-1) and privacy **AES** (AES-128). Choose separate authentication and privacy keys of 16–31 characters. Select Read Only if the version offers an access level. Apply the profile. Voltwatch issues only GET requests.
4. Install Python 3.11 or newer with Tk support. Extract the entire ZIP into a writable folder on the CyberPower computer. Copy **connection.cyberpower.example.toml** to **connection.toml** there. Enter the same username, both keys, and the SNMP Local Port. Keep quotes around strings in TOML. If your profile uses SHA256, set auth_protocol to "SHA256".
5. Double-click **Install Desktop Shortcut.cmd**, then open **Voltwatch** on the desktop. Select **Open full dashboard** for trends or **Outage history** for observed on-battery periods.

The browser login and SNMP profile are separate. A timeout means the monitor did not receive an SNMP response. Check the local UDP listener, profile IP, keys and protocols. A response with no supported readings means the agent did not return the queried CyberPower CPS-MIB objects. Field availability depends on your PowerPanel version and UPS firmware. Compare the first charge, input voltage and estimated runtime against PowerPanel's dashboard.

Existing APC installations continue to use the APC profile when vendor is omitted. Keep each installation's real connection.toml and history.sqlite3 on its own computer.

References: CyberPower PowerPanel Business User's Manual, section 3.4.2.3, Local – SNMP Settings, and CyberPower CPS-MIB.

https://www.cyberpower.com/global/en/product/sku/powerpanel_business_for_windows#downloads
https://github.com/librenms/librenms/blob/master/mibs/cyberpower/CPS-MIB
