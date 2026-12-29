import unittest
from copy import deepcopy

from outages import merge, summarize


def transfer(start, restored, source="powerchute", *, last=None, **fields):
    if last is None:
        last = restored if source == "powerchute" else restored - 1
    return dict(
        start=start,
        last=last,
        observed_transfer=True,
        restored=restored,
        outcome="Utility restored" if restored is not None else "On battery",
        source=source,
        samples=0,
        **fields,
    )


class TestOutageMerge(unittest.TestCase):
    def test_exact_times_and_telemetry_across_three_sources(self):
        samples = summarize(
            [
                {"t": 50, "status": "On utility"},
                {"t": 110, "status": "On battery", "charge": 100, "load": 0, "runtime": 40},
                {"t": 170, "status": "On battery", "charge": 95, "load": 10},
                {"t": 230, "status": "On utility"},
            ],
            230,
        )
        watched = [transfer(102, 185, "status")]
        logged = [transfer(101, 183, initial_runtime=None)]
        before = deepcopy((samples, watched, logged))
        (row,) = merge(samples, watched, logged)
        self.assertEqual((samples, watched, logged), before)
        self.assertEqual((row["start"], row["restored"], row["source"]), (101, 183, "powerchute"))
        self.assertEqual((row["first_charge"], row["last_charge"]), (100, 95))
        self.assertEqual((row["average_load"], row["initial_runtime"]), (5, 40))
        self.assertEqual(row["samples"], 2)

    def test_delayed_utility_sample_does_not_swallow_a_second_outage(self):
        samples = summarize(
            [{"t": 100, "status": "On battery", "charge": 98}, {"t": 160, "status": "On utility"}],
            160,
        )
        logged = [transfer(120, 123)]
        self.assertEqual(merge(samples, [], logged), logged + samples)
        watched = [transfer(98, 102, "status")]
        later, earlier = merge(samples, watched, logged)
        self.assertEqual(later, logged[0])
        self.assertEqual((earlier["start"], earlier["restored"]), (98, 102))
        self.assertEqual(earlier["first_charge"], 98)

    def test_lag_and_closely_spaced_events(self):
        for second in (102, 103, 104):
            with self.subTest(second=second):
                logged = [transfer(100, 101), transfer(second, second + 1)]
                watched = [transfer(second + 2, second + 3, "status"), transfer(102, 103, "status")]
                self.assertEqual(merge([], watched, logged), logged[::-1])
                self.assertEqual(merge([], watched, logged[:1]), [watched[0], logged[0]])
        # A precise match wins over an adjacent transfer within the lag allowance.
        watched = [transfer(102, 103, "status"), transfer(100, 101, "status")]
        self.assertEqual(merge([], watched, logged[:1]), [watched[0], logged[0]])

    def test_minute_readings_from_two_dips_are_not_one_charge_drop(self):
        samples = summarize(
            [
                {"t": 100, "status": "On battery", "charge": 99, "load": 30},
                {"t": 160, "status": "On battery", "charge": 94, "load": 20},
            ],
            161,
        )
        newer, older = merge(samples, [], [transfer(100, 102), transfer(160, 161)])
        self.assertEqual((newer["start"], older["start"]), (160, 100))
        self.assertEqual(older["first_charge"], 99)
        self.assertIsNone(older.get("last_charge"))
        self.assertIsNone(older.get("average_load"))

    def test_sustained_new_transfer_is_not_reporting_lag(self):
        logged = [transfer(100, 102)]
        watched = [transfer(103, None, "status", last=115)]
        self.assertEqual(merge([], watched, logged), watched + logged)

    def test_interrupted_fragments_within_one_logged_outage(self):
        before = transfer(100, None, "status", last=112)
        before["outcome"] = "Observation interrupted"
        after = transfer(160, 190, "status")
        after["observed_transfer"] = False
        logged = [transfer(100, 190)]
        self.assertEqual(merge([], [before, after], logged), logged)
        self.assertEqual(merge([], [before, after], []), [after, before])

    def test_fast_watcher_starts_mid_transfer(self):
        samples = summarize(
            [
                {"t": 40, "status": "On utility"},
                {"t": 100, "status": "On battery"},
                {"t": 160, "status": "On battery"},
            ],
            175,
        )
        status = transfer(130, 167, "status")
        status["observed_transfer"] = False
        (row,) = merge(samples, [status], [])
        self.assertTrue(row["observed_transfer"])
        self.assertEqual((row["start"], row["restored"]), (100, 167))

    def test_interruption_and_ongoing_outages(self):
        samples = summarize([{"t": 110, "status": "On battery", "load": 0}], 120)
        watched = [transfer(100, None, "status", last=120)]
        (active,) = merge(samples, watched, [])
        self.assertEqual(active["outcome"], "On battery")
        self.assertEqual((active["start"], active["last"], active["average_load"]), (100, 120, 0))
        (complete,) = merge(samples, watched, [transfer(100, 121)])
        self.assertEqual((complete["outcome"], complete["restored"]), ("Utility restored", 121))

        watched[0]["outcome"] = "Observation interrupted"
        (interrupted,) = merge(samples, watched, [])
        self.assertEqual(interrupted["outcome"], "Observation interrupted")
        samples[0].update(restored=170, outcome="Utility restored")
        (later,) = merge(samples, watched, [])
        self.assertEqual((later["start"], later["restored"]), (100, 170))
        self.assertEqual(later["outcome"], "Utility restored")

    def test_distinct_devices_and_empty_history(self):
        self.assertEqual(merge([], [], []), [])
        logged = [transfer(100, 104, serial="B")]
        watched = [transfer(101, 105, "status", serial="A")]
        self.assertEqual(merge([], watched, logged), watched + logged)
