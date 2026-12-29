"""SNMP credentials shared by telemetry and lightweight status checks."""


def snmp_auth(cfg: dict, default_protocol: str):
    from pysnmp.hlapi.v3arch.asyncio import (
        CommunityData,
        UsmUserData,
        usmAesCfb128Protocol,
        usmHMAC192SHA256AuthProtocol,
        usmHMACSHAAuthProtocol,
    )

    if str(cfg.get("version", "3")) == "1":
        return CommunityData(cfg["community"], mpModel=0)
    protocol = cfg.get("auth_protocol", default_protocol).upper()
    return UsmUserData(
        cfg["user"],
        cfg["auth_password"],
        cfg["privacy_password"],
        authProtocol={
            "SHA": usmHMACSHAAuthProtocol,
            "SHA1": usmHMACSHAAuthProtocol,
            "SHA256": usmHMAC192SHA256AuthProtocol,
        }[protocol],
        privProtocol=usmAesCfb128Protocol,
    )
