import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import history


class HistoryTest(unittest.TestCase):
    def test_one_per_hour_pruned_after_24h(self):
        with tempfile.TemporaryDirectory() as d:
            out, hist = os.path.join(d, "out"), os.path.join(d, "hist")
            os.makedirs(out)
            now = datetime(2026, 12, 9, 1, 5, tzinfo=timezone.utc)

            def obs(t):
                st = {"id": "A", "time": t.isoformat(), "temp": 20, "today": 0}
                with open(os.path.join(out, "obs.json"), "w") as f:
                    json.dump({"weather": {"data": [st]}, "rain": {"data": [st]}}, f)

            obs(now)
            self.assertTrue(history.update(out, hist, now))
            self.assertFalse(history.update(out, hist, now + timedelta(minutes=10)))
            later = now + timedelta(hours=26)
            obs(later)
            self.assertTrue(history.update(out, hist, later))
            with open(os.path.join(out, "hist", "index.json")) as f:
                self.assertEqual([x["file"] for x in json.load(f)], ["2026121011.json"])

    def test_stale_observations_not_saved(self):
        with tempfile.TemporaryDirectory() as d:
            st = {"id": "A", "time": "2026-12-01T00:00:00+08:00"}
            with open(os.path.join(d, "obs.json"), "w") as f:
                json.dump({"weather": {"data": [st]}, "rain": {"data": [st]}}, f)
            self.assertFalse(history.update(d, os.path.join(d, "h"), datetime(2026, 12, 9, tzinfo=timezone.utc)))


if __name__ == "__main__":
    unittest.main()
