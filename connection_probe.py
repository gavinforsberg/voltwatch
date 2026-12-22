"""One read-only connection check, independent of the running desktop collector."""

import asyncio

import macos_ups
import monitor

TIMEOUT_SECONDS = 15
TIMEOUT_HINT = (
    "No reply. Check the SNMP address, UDP port and read access. "
    "The agent may silently reject mismatched credentials."
)


async def _read_snmp(snmp: dict) -> dict:
    # Bound the whole exchange, including discovery and any single-OID retries.
    async with asyncio.timeout(TIMEOUT_SECONDS):
        return await monitor.poll(snmp, probe=True)


def _snmp_hint(error: ConnectionError) -> str:
    # Never forward arbitrary agent responses or library diagnostics into the form.
    message = str(error)
    if message.startswith("SNMP RequestTimedOut"):
        return TIMEOUT_HINT
    if message.startswith("SNMP UnknownUserName"):
        return "Check the SNMPv3 username against the agent's read profile."
    if message.startswith("SNMP WrongDigest"):
        return "Check the authentication protocol and authentication passphrase."
    if message.startswith("SNMP DecryptionError"):
        return "Check that the privacy protocol is AES-128 and the privacy passphrase matches."
    if message.startswith("SNMP UnsupportedSecurityLevel"):
        return "Enable both authentication and privacy in the SNMPv3 read profile."
    if message.startswith("PowerChute reports lost communication"):
        return "PowerChute lost contact with the UPS. Check the USB connection."
    if message.startswith("No supported"):
        return "The agent returned no UPS readings. Check the UPS brand and read permissions."
    return "Could not read the UPS. Check the SNMP address, UDP port and access settings."


def _summary(row: dict, snmp: dict | None) -> str:
    model = str(row.get("model") or "")
    if snmp and any(
        isinstance(secret, str) and secret and secret in model
        for secret in (
            snmp.get("community"),
            snmp.get("auth_password"),
            snmp.get("privacy_password"),
        )
    ):
        model = ""
    model = " ".join(model.split())[:80]
    charge = row.get("charge")
    status = row.get("status")
    details = []
    if model and model.lower() not in ("unknown", "n/a"):
        details.append(model)
    if status and status != "Unknown":
        details.append(status)
    if type(charge) in (int, float) and 0 <= charge <= 100:
        details.append(f"{charge:g}% charge")
    if not details:
        raise ConnectionError("No UPS model or live readings found. Check the device connection.")
    return "Connected · " + " · ".join(details)


def test_connection(snmp: dict | None) -> str:
    """Test a proposed profile on a worker thread without writing settings or history."""
    if snmp is None:
        try:
            return _summary(macos_ups.poll(), None)
        except ConnectionError:
            raise  # The native reader supplies device-specific, credential-free guidance.
        except Exception:
            raise ConnectionError(
                "Could not read the USB UPS. Check its connection to this Mac."
            ) from None

    monitor.validate_snmp(snmp)
    try:
        row = asyncio.run(_read_snmp(snmp))
    except TimeoutError:
        raise ConnectionError(TIMEOUT_HINT) from None
    except ConnectionError as error:
        raise ConnectionError(_snmp_hint(error)) from None
    except ImportError:
        raise ConnectionError(
            "SNMP libraries are missing. Reinstall Voltwatch or install requirements.txt."
        ) from None
    except Exception:
        raise ConnectionError("Check the agent address, SNMP settings and credentials.") from None
    return _summary(row, snmp)
