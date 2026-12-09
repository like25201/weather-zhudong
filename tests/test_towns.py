import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import towns


def records(county, town):
    el = [{"ElementName": n, "ElementValue": None, "Time": [{"DataTime": "2026-12-09T12:00:00+08:00", "ElementValue": [{"V": "1"}]}]}
          for n in ("溫度", "天氣現象", "紫外線指數")]
    return {"Locations": [{"LocationsName": county, "Location": [
        {"LocationName": town, "Latitude": "24.7", "Longitude": "121.1", "WeatherElement": el}]}]}


class TownsTest(unittest.TestCase):
    def test_writes_index_refreshes_after_3h_and_keeps_old_on_failure(self):
        with tempfile.TemporaryDirectory() as d:
            out, cache = os.path.join(d, "out"), os.path.join(d, "cache")
            ok = lambda ds: records("新竹縣", "竹東鎮")
            self.assertTrue(towns.update(out, cache, ok, clock=lambda: 100000))
            self.assertFalse(towns.update(out, cache, ok, clock=lambda: 100600))

            def boom(ds):
                raise RuntimeError("HTTP 500")

            self.assertFalse(towns.update(out, cache, boom, clock=lambda: 200000))
            with open(os.path.join(out, "towns", "index.json"), encoding="utf-8") as f:
                index = json.load(f)
            self.assertEqual(len(index), 22)
            self.assertEqual(index[0]["towns"][0], ["竹東鎮", 24.7, 121.1])
            with open(os.path.join(out, "towns", "c00.json"), encoding="utf-8") as f:
                self.assertNotIn("紫外線指數", json.load(f)["towns"]["竹東鎮"]["hourly"])

    def test_county_mismatch_rejected(self):
        get = lambda ds: records("甲縣" if ds.endswith("001") else "乙縣", "鎮")
        with self.assertRaises(ValueError):
            towns.county_file(get, "F-D0047-001", "F-D0047-003")


if __name__ == "__main__":
    unittest.main()
