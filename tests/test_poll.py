import importlib.util
import unittest
from unittest.mock import patch

import cyberpower
from monitor import PollSession, poll


@unittest.skipUnless(importlib.util.find_spec("pysnmp"), "requires SNMP dependencies")
class PollTests(unittest.IsolatedAsyncioTestCase):
    async def test_unreachable_agent_does_not_disable_batches(self):
        from pysnmp.proto.errind import requestTimedOut

        session = PollSession()
        cfg = {
            "user": "fixture",
            "auth_password": "fixture-auth",
            "privacy_password": "fixture-privacy",
        }
        with patch("pysnmp.hlapi.v3arch.asyncio.get_cmd", return_value=(requestTimedOut, 0, 0, [])):
            with self.assertRaises(ConnectionError):
                await poll(cfg, session=session)
        self.assertTrue(session.batching)

    async def test_batch_and_single_oid_fallback(self):
        from pysnmp.proto.rfc1902 import Integer, ObjectName, OctetString
        from pysnmp.proto.rfc1905 import noSuchInstance

        for reject_batch in (False, True):
            with self.subTest(reject_batch=reject_batch):
                calls = []
                # Resolve the requested field list in the same order as the profile.
                fields = iter(cyberpower.OIDS.items())

                async def get(engine, auth, target, context, *requests, **kwargs):
                    calls.append(len(requests))
                    if reject_batch and len(requests) > 1:
                        return None, 1, 0, []
                    pairs = []
                    for _ in requests:
                        key, oid = next(fields)
                        value = {
                            "model": OctetString("Fixture UPS"),
                            "runtime": Integer(60000),
                        }.get(key, noSuchInstance)
                        pairs.append((ObjectName(cyberpower.BASE + oid), value))
                    return None, 0, 0, pairs

                with patch("pysnmp.hlapi.v3arch.asyncio.get_cmd", get):
                    session = PollSession()
                    cfg = {
                        "vendor": "cyberpower",
                        "user": "fixture",
                        "auth_password": "fixture-auth",
                        "privacy_password": "fixture-privacy",
                    }
                    result = await poll(cfg, session=session)
                    first_calls = calls.copy()
                    calls.clear()
                    fields = iter(cyberpower.OIDS.items())
                    await poll(cfg, session=session)
                    self.assertEqual(max(calls) == 1, reject_batch)
                    calls = first_calls
                self.assertEqual(result["runtime"], 10)
                self.assertEqual(result["model"], "Fixture UPS")
                self.assertTrue(calls[0] > 1)
                if reject_batch:
                    self.assertEqual(calls.count(1), len(cyberpower.OIDS))
                else:
                    self.assertLess(len(calls), len(cyberpower.OIDS))


class PackTests(unittest.IsolatedAsyncioTestCase):
    async def test_manual_date_skips_pack_walk(self):
        from unittest.mock import AsyncMock

        import apc

        get_next = AsyncMock()
        await apc.enrich(
            {"replaced": "2020-01-01"}, get_next, {"suggested_replacement": "2025-01-01"}
        )
        get_next.assert_not_awaited()

    async def test_end_of_column_and_stalled_cursor(self):
        from unittest.mock import Mock

        import apc

        calls = []

        async def get_next(cursor):
            calls.append(cursor)
            oid, label = {
                1: (cursor + (1, 1), "2030-01-01"),
                2: (cursor[:-3] + (9, 1, 1), "2020-01-01"),
                3: (cursor + (1,), "2028-01-01"),
                4: (cursor, "2019-01-01"),
            }[len(calls)]
            value = Mock()
            value.prettyPrint.return_value = label
            return None, 0, 0, [(oid, value)]

        self.assertEqual(await apc.apc_pack_dates(get_next), ["2028-01-01", "2030-01-01"])
        self.assertEqual(len(calls), 4)
