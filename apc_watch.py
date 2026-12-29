"""Lightweight APC output checks between full one-minute telemetry samples."""

import asyncio
import logging
from collections.abc import Callable
from time import monotonic, time

import apc
from snmp_client import snmp_auth

STATUS_OID = apc.BASE + apc.OIDS["status"]
INITIAL_BACKOFF = 3
LinkCallback = Callable[[int, bool], None]


async def _watch(
    cfg: dict, on_status: Callable[[int, str], None], *, on_link: LinkCallback | None = None
) -> None:
    from pysnmp.hlapi.v3arch.asyncio import (
        ContextData,
        ObjectIdentity,
        ObjectType,
        SnmpEngine,
        UdpTransportTarget,
        get_cmd,
    )

    address = (cfg.get("host", "127.0.0.1"), int(cfg.get("port", 161)))
    delay = INITIAL_BACKOFF
    while True:
        engine = None
        try:
            engine = SnmpEngine()
            auth = snmp_auth(cfg, apc.AUTH)
            target = await UdpTransportTarget.create(address, timeout=0.7, retries=0)
            context = ContextData()
            request = ObjectType(ObjectIdentity(STATUS_OID))
            deadline = monotonic()
            while True:
                # Bound SNMPv3 discovery too. Never overlap reads or replay missed ticks.
                async with asyncio.timeout(1):
                    err, status, _, pairs = await get_cmd(
                        engine, auth, target, context, request, lookupMib=False
                    )
                if err or status or len(pairs) != 1 or str(pairs[0][0]) != STATUS_OID:
                    raise ConnectionError
                code = int(pairs[0][1])
                timestamp = int(time())
                on_status(timestamp, apc.STATES.get(code, "Unknown"))
                if on_link and delay > INITIAL_BACKOFF:
                    on_link(timestamp, True)
                delay = INITIAL_BACKOFF
                deadline += 1
                now = monotonic()
                if deadline <= now:
                    deadline = now + 1
                await asyncio.sleep(deadline - now)
        except Exception as exc:
            # Never log the SNMP exception text; it can contain connection details.
            if delay == INITIAL_BACKOFF:
                if on_link:
                    on_link(int(time()), False)
                logging.getLogger("voltwatch").warning(
                    "APC status checks interrupted (%s). Retrying.", type(exc).__name__
                )
        finally:
            if engine is not None:
                engine.close_dispatcher()
        await asyncio.sleep(delay)
        delay = min(60, delay * 2)


def run(
    cfg: dict, on_status: Callable[[int, str], None], *, on_link: LinkCallback | None = None
) -> None:
    """Run in a dedicated thread. The regular collector reports missing dependencies."""
    try:
        asyncio.run(_watch(cfg, on_status, on_link=on_link))
    except ModuleNotFoundError:
        return
