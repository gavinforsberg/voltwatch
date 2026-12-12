import importlib.util
import unittest
from unittest.mock import patch

import cyberpower
from monitor import poll


@unittest.skipUnless(importlib.util.find_spec("pysnmp"), "requires SNMP dependencies")
class PollTests(unittest.IsolatedAsyncioTestCase):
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
                    result = await poll(
                        {
                            "vendor": "cyberpower",
                            "user": "fixture",
                            "auth_password": "fixture-auth",
                            "privacy_password": "fixture-privacy",
                        }
                    )
                self.assertEqual(result["runtime"], 10)
                self.assertEqual(result["model"], "Fixture UPS")
                self.assertTrue(calls[0] > 1)
                if reject_batch:
                    self.assertEqual(calls.count(1), len(cyberpower.OIDS))
                else:
                    self.assertLess(len(calls), len(cyberpower.OIDS))
