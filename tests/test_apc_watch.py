import asyncio
import importlib.util
import unittest
from unittest.mock import Mock, patch

import apc
import apc_watch

API = "pysnmp.hlapi.v3arch.asyncio."
OID = apc.BASE + apc.OIDS["status"]


def reply(code, oid=OID):
    return None, 0, 0, [(oid, code)]


@unittest.skipUnless(importlib.util.find_spec("pysnmp"), "requires SNMP dependencies")
class WatchTests(unittest.IsolatedAsyncioTestCase):
    async def watch(self, cfg, replies):
        from pysnmp.hlapi.v3arch.asyncio import ObjectIdentity

        self.engines = []
        self.samples = []
        self.link = []
        self.now = 0.0
        self.waits = []

        def engine():
            instance = Mock()
            self.engines.append(instance)
            return instance

        async def read(*args, **kwargs):
            if not replies:
                raise asyncio.CancelledError
            self.now += 0.125
            result = replies.pop(0)
            if isinstance(result, Exception):
                raise result
            return result

        async def sleep(delay):
            self.waits.append(delay)
            self.now += delay

        self.enterContext(patch(API + "SnmpEngine", engine))
        self.target = self.enterContext(patch(API + "UdpTransportTarget.create"))
        self.oid = self.enterContext(patch(API + "ObjectIdentity", wraps=ObjectIdentity))
        self.get = self.enterContext(patch(API + "get_cmd", side_effect=read))
        self.enterContext(patch("apc_watch.monotonic", lambda: self.now))
        self.enterContext(patch("apc_watch.time", lambda: 100.9375 + self.now))
        self.enterContext(patch("apc_watch.asyncio.sleep", sleep))
        with self.assertRaises(asyncio.CancelledError):
            await apc_watch._watch(
                cfg,
                lambda t, status: self.samples.append((t, status)),
                on_link=lambda t, ok: self.link.append(ok),
            )
        for instance in self.engines:
            instance.close_dispatcher.assert_called_once_with()

    async def test_one_status_per_second_in_one_session(self):
        cfg = {
            "port": 1161,
            "user": "fixture",
            "auth_password": "fixture-auth",
            "privacy_password": "fixture-privacy",
        }
        await self.watch(cfg, [reply(code) for code in (2, 3, 13, 4, 12, 15, 28)])
        self.assertEqual(
            self.samples,
            [
                (101, "On utility"),
                (102, "On battery"),
                (103, "Eco mode"),
                (104, "Boosting"),
                (105, "Trimming"),
                (106, "Battery test"),
                (107, "Self-test"),
            ],
        )
        self.assertEqual(self.link, [])
        self.assertEqual(self.waits, [0.875] * 7)
        self.assertEqual(len(self.engines), 1)
        self.target.assert_awaited_once_with(("127.0.0.1", 1161), timeout=0.7, retries=0)
        self.oid.assert_called_once_with(OID)
        first = self.get.await_args_list[0].args
        self.assertEqual(len(first), 5)
        for call in self.get.await_args_list:
            self.assertEqual(call.args, first)

    async def test_reconnects_without_inventing_a_restore_or_logging_private_data(self):
        from pysnmp.proto.errind import requestTimedOut
        from pysnmp.proto.rfc1905 import noSuchInstance

        replies = [
            reply(3),
            RuntimeError("fixture-secret"),
            (requestTimedOut, 0, 0, []),
            (None, 2, 0, [(OID, 2)]),
            reply(2, "1.2.3"),
            reply(noSuchInstance),
            (None, 0, 0, []),
            reply(3),
            (None, 0, 0, []),
            reply(2),
        ]
        with self.assertLogs("voltwatch", level="WARNING") as logs:
            await self.watch({"version": 1, "community": "fixture-secret"}, replies)
        self.assertNotIn("fixture-secret", str(logs.output))
        self.assertEqual([s for _, s in self.samples], ["On battery", "On battery", "On utility"])
        self.assertEqual(self.waits, [0.875, 3, 6, 12, 24, 48, 60, 0.875, 3, 0.875])
        self.assertEqual(self.link, [False, True, False, True])
        self.assertEqual(len(self.engines), 8)
