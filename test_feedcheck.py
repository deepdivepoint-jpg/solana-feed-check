import tempfile
import unittest
from pathlib import Path
from feedcheck import compare, replay, budget, read_feed


class Checks(unittest.TestCase):
    def test_fixture(self):
        r = compare("reference.csv", "candidate.csv")
        self.assertEqual(r, dict(reference_unique=5, candidate_unique=5, matched=4,
                        reference_only=1, candidate_only=1, reference_duplicates=0,
                        candidate_duplicates=1, coverage_pct=80.0,
                        arrival_delta_ms_p50=10, arrival_delta_ms_p95=60))

    def test_boundaries(self):
        self.assertTrue(replay(1, 10001, 10000)["on_boundary"])
        self.assertEqual(replay(1, 10002, 10000)["outside_window"], 1)
        self.assertRaises(ValueError, replay, 2, 1, 10000)
        self.assertEqual(budget(101, 60, 30, 100, 200000)["batched_requests"], 86400)
        self.assertEqual(budget(100, 60, 30, 100, 2500)["min_interval_seconds"], 1037)
        self.assertRaises(ValueError, budget, 1, 1, 1, 101, 1)

    def test_rounding(self):
        for n in (1, 100, 101, 311):
            for cap in (1, 100, 2500, 200000):
                t = budget(n, 60, 30, 100, cap)["min_interval_seconds"]
                if t:
                    self.assertGreaterEqual(budget(n, t, 30, 100, cap)["remaining"], 0)
                    self.assertLess(budget(n, t-1, 30, 100, cap)["remaining"], 0)

    def test_bad_and_disjoint(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / "test.csv"
            for text in ("", "event_id,received_ms\nx,-1", "event_id,received_ms\nx,2,3"):
                p.write_text(text)
                self.assertRaises(ValueError, read_feed, p)
            p.write_text("event_id,received_ms\nz,9\nz,1")
            self.assertEqual(read_feed(p), ({"z": 1}, 1))
            self.assertIsNone(compare(p, "candidate.csv")["arrival_delta_ms_p95"])
