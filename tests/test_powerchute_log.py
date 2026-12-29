"""PowerChute event log import with synthetic local timestamps."""

import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import powerchute_log
from powerchute_log import read_transfers


def stamp(second: int) -> int:
    return int(datetime(2024, 2, 5, 13, 45, second).timestamp())


class PowerChuteLogTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "EventLog.txt"

    def read(self, lines, encoding="utf-8"):
        self.path.write_bytes(("\r\n".join(lines) + "\r\n").encode(encoding))
        return read_transfers(self.path)

    def test_order_duplicates_and_windows_encodings(self):
        rows = [
            "2/5/24 13:45:00 No Longer On Battery",
            "2/5/24 13:45:01 On Battery",
            "02/05/2024 13:45:01 On Battery",
            "02/05/2024 13:45:02 No Longer On Battery",
            "2/5/24 13:45:02 On Line (Green Mode) - Entered",
            "2/5/24 13:45:05 SNMPV3: Café",
            "2/5/24 13:45:07 On Battery",
            "2/5/24 13:45:11 No Longer On Battery",
            "2/5/24 13:45:11 No Longer On Battery",
            "2/5/24 13:45:14 On Battery",
        ]
        expected = [(stamp(1), stamp(2)), (stamp(7), stamp(11))]
        for encoding in ("utf-8-sig", "cp1252", "utf-16"):
            for newest_first in (True, False):
                with self.subTest(encoding=encoding, newest_first=newest_first):
                    lines = rows[::-1] if newest_first else rows
                    self.assertEqual(self.read(lines, encoding), expected)

    def test_unrelated_events_cannot_start_or_complete_a_transfer(self):
        rows = [
            "2/5/24 13:45:01 On Line (Green Mode) - Exited",
            "2/5/24 13:45:03 AVR Trim Active",
            "2/5/24 13:45:04 AVR Trim No Longer Active",
            "2/5/24 13:45:05 Self Test Initiated",
            "2/5/24 13:45:06 Self Test Passed",
            "2/5/24 13:45:07 SNMPV3: On Battery",
            "2/5/24 13:45:08 No Longer On Battery",
            "2/5/24 13:45:09 On Battery",
            "2/5/24 13:45:10 No Longer On Battery alarm disabled",
            "2/5/24 13:45:11 On Line (Green Mode) - Entered",
        ]
        self.assertEqual(self.read(rows[:5]), [])
        self.assertEqual(self.read(rows), [])

    def test_gaps_and_conflicting_transitions_do_not_link_separate_transfers(self):
        for interruption in (
            "Monitoring Started",
            "Monitoring Stopped",
            "Communication Established",
            "Communication Lost",
            "Communication Not Established",
            "Communication Restored",
            "On Battery",
        ):
            with self.subTest(interruption=interruption):
                rows = [
                    "2/5/24 13:45:01 On Battery",
                    f"2/5/24 13:45:02 {interruption}",
                    "2/5/24 13:45:03 No Longer On Battery",
                    "2/5/24 13:45:04 On Battery",
                    "2/5/24 13:45:04 No Longer On Battery",
                    "2/5/24 13:45:05 On Battery",
                    "2/5/24 13:45:06 No Longer On Battery",
                ]
                self.assertEqual(self.read(rows), [(stamp(5), stamp(6))])

    def test_bad_exports_do_not_reveal_file_names_or_contents(self):
        self.path = self.path.with_name("PRIVATE.txt")
        with self.assertRaises(ValueError) as error:
            read_transfers(self.path)
        self.assertNotIn("PRIVATE", str(error.exception))
        for rows in (
            [],
            ["2/5/24 13:45:01 PRIVATE"],
            ["2/31/24 13:45:01 PRIVATE"],
            ["2/5/24 13:45:01 On Battery", "PRIVATE", "2/5/24 13:45:03 No Longer On Battery"],
            ["\x00\x00PRIVATE"],
        ):
            with self.subTest(rows=rows), self.assertRaises(ValueError) as error:
                self.read(rows)
            self.assertNotIn("PRIVATE", str(error.exception))

    def test_size_limit_rejects_partial_import(self):
        with patch.object(powerchute_log, "MAX_BYTES", 64):
            with self.assertRaisesRegex(ValueError, "MiB"):
                self.read(
                    ["2/5/24 13:45:01 On Battery", "2/5/24 13:45:03 No Longer On Battery", " " * 64]
                )
