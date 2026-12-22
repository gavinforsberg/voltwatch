"""Read, validate and atomically replace the desktop's private connection profile."""

import ipaddress
import json
import os
import re
import tempfile
import tomllib
from datetime import date, time
from pathlib import Path

import battery_plan
import monitor


def read_profile(path: Path) -> dict:
    """Parse before editing. Incomplete SNMP profiles can be corrected in the form."""
    try:
        return tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        # TOML errors may quote key names containing part of a malformed password.
        position = re.search(r"\(at line \d+, column \d+\)$", str(exc))
        where = f" {position[0]}" if position else ""
        raise ValueError(f"Use a valid UTF-8 TOML profile{where}.") from None


def _check_host(host: str) -> None:
    """The collector uses PySNMP's IPv4 transport with a separate UDP port."""
    try:
        ipaddress.IPv4Address(host)
        return
    except ipaddress.AddressValueError:
        pass

    name = host.removesuffix(".")
    if (
        len(name) > 253
        or re.fullmatch(r"[0-9.]+", name)
        or any(
            not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", part)
            for part in name.split(".")
        )
    ):
        raise ValueError("Enter a hostname or IPv4 address. Put the UDP port in its own field.")


def make_profile(base: dict, snmp: dict | None) -> dict:
    """Replace the connection, preserving planning and other non-SNMP settings."""
    result = dict(base)
    battery_plan.validate(result.get("battery", {}))
    if snmp is None:
        result.pop("snmp", None)
        return result
    monitor.validate_snmp(snmp)
    config = snmp.copy()
    if "host" in config:
        config["host"] = config["host"].strip()
        _check_host(config["host"])
    if str(config.get("version", "3")) == "3":
        if str(config.get("privacy_protocol", "AES")).upper() not in ("AES", "AES128", "AES-128"):
            raise ValueError("Use AES-128 privacy for SNMPv3.")
        # Do not retain an unused community string when changing protocols.
        config.pop("community", None)
    else:
        for key in (
            "user",
            "auth_password",
            "privacy_password",
            "auth_protocol",
            "privacy_protocol",
        ):
            config.pop(key, None)
    result["snmp"] = config
    return result


def _key(name: str) -> str:
    return name if re.fullmatch(r"[A-Za-z0-9_-]+", name) else _value(name)


def _value(value) -> str:
    """Encode the types produced by tomllib, including dates in battery history."""
    if isinstance(value, str):
        # TOML and JSON share these escapes. TOML additionally forbids a raw DEL.
        return json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007f")
    if isinstance(value, (int, float)):
        return str(value).lower()
    if isinstance(value, (date, time)):
        return value.isoformat()
    if isinstance(value, list):
        return "[" + ", ".join(_value(v) for v in value) + "]"
    if isinstance(value, dict):
        return "{" + ", ".join(f"{_key(k)} = {_value(v)}" for k, v in value.items()) + "}"
    raise ValueError("Unsupported value in the connection profile.")


def _serialize(doc: dict) -> str:
    lines = [f"{_key(k)} = {_value(v)}" for k, v in doc.items() if not isinstance(v, dict)]
    for section, fields in doc.items():
        if isinstance(fields, dict):
            if lines:
                lines.append("")
            lines.append(f"[{_key(section)}]")
            lines.extend(f"{_key(k)} = {_value(v)}" for k, v in fields.items())
    return "\n".join(lines) + "\n"


def _private_windows_file(path: Path) -> None:
    """Windows ignores POSIX mode bits. Restrict access before writing any credentials."""
    import ctypes as ct
    from ctypes import wintypes as wt

    advapi = ct.WinDLL("advapi32", use_last_error=True)
    kernel = ct.WinDLL("kernel32", use_last_error=True)
    convert = advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW
    convert.argtypes = [wt.LPCWSTR, wt.DWORD, ct.POINTER(ct.c_void_p), wt.LPDWORD]
    set_security = advapi.SetFileSecurityW
    set_security.argtypes = [wt.LPCWSTR, wt.DWORD, ct.c_void_p]
    kernel.LocalFree.argtypes = [ct.c_void_p]
    kernel.LocalFree.restype = ct.c_void_p
    descriptor = ct.c_void_p()
    # Protected DACL granting file access only to the owner (OWNER RIGHTS SID).
    if not convert("D:P(A;;FA;;;OW)", 1, ct.byref(descriptor), None):
        raise ct.WinError(ct.get_last_error())
    try:
        # DACL_SECURITY_INFORMATION | PROTECTED_DACL_SECURITY_INFORMATION
        if not set_security(str(path), 0x80000004, descriptor):
            raise ct.WinError(ct.get_last_error())
    finally:
        kernel.LocalFree(descriptor)


def save_profile(path: Path, doc: dict) -> None:
    """Validate before touching disk and leave the old file intact on failure."""
    text = _serialize(make_profile(doc, doc.get("snmp")))
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    file = tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        newline="\n",
        dir=path.parent,
        prefix=".voltwatch-",
        suffix=".tmp",
        delete=False,
    )
    pending = Path(file.name)
    try:
        with file:
            if os.name == "nt":
                _private_windows_file(pending)
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        os.replace(pending, path)
    finally:
        pending.unlink(missing_ok=True)
