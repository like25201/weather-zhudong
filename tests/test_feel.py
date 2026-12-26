"""任務 20261226-01：早晚報竹東體感（Open-Meteo 模式估算）。"""
import io, json, os, sys, tempfile, unittest
from datetime import datetime
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import evening, feel, fetch, morning
from test_morning import records

at = lambda h, m=0, d=26: datetime(2026, 12, d, h, m, tzinfo=fetch.TPE)


def doc(day="2026-12-26", values=None, fetched=None):
    values = values or {h: 3.4 + abs(h - 6) * 0.5 for h in range(24)}
    return {"fetched": (fetched or at(5, 30)).isoformat(),
            "data": [{"t": f"{day}T{h:02d}:00", "at": v} for h, v in values.items()]}


def forecast(day="2026-12-26", taipei_low="11"):
    rows = [{"t": f"{day}T{h:02d}:00:00+08:00", "Temperature": str(v)}
            for h, v in ((0, 9), (6, 8), (12, 11), (15, 10), (21, 9))]
    return {"hourly": {"ok": True, "fetched": at(5, 30).isoformat(), "data": {"溫度": rows}},
            "taipei": {"ok": True, "data": {"最低溫度": [
                {"t": f"{day}T06:00:00+08:00", "end": f"{day}T18:00:00+08:00", "MinTemperature": taipei_low}]}}}


class Download(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = t.name

    def body(self, values):
        payload = {"hourly": {"time": [f"2026-12-26T{h:02d}:00" for h in range(len(values))],
                              "apparent_temperature": values}}
        return lambda url, timeout: io.BytesIO(json.dumps(payload).encode())

    def test_writes_source_values_unchanged(self):
        self.assertTrue(feel.download(self.dir, at(5), self.body([3.4, 2.6])))
        got = feel.load(self.dir)
        self.assertEqual([r["at"] for r in got["data"]], [3.4, 2.6])

    def test_failure_removes_old_file(self):
        def boom(url, timeout):
            raise OSError("403")
        for opener in (boom, self.body([None, None]),
                       lambda url, timeout: io.BytesIO(b"not json"),
                       lambda url, timeout: io.BytesIO(b'{"error": true}')):
            feel.download(self.dir, at(5), self.body([3.4]))
            self.assertFalse(feel.download(self.dir, at(6), opener))
            self.assertIsNone(feel.load(self.dir))


class Value(unittest.TestCase):
    def test_lowest_of_window_rounded(self):
        d = doc(values={**{h: 9.0 for h in range(24)}, 2: -1.0, 7: 2.5})
        self.assertEqual(feel.lowest(d, "2026-12-26", 6, at(5, 40)), (3, "清晨"))
        self.assertEqual(feel.lowest(d, "2026-12-26", 0, at(5, 40)), (-1, "凌晨"))

    def test_missing_hour_stale_or_absent_is_none(self):
        hole = {h: 3.0 for h in range(24) if h != 14}
        self.assertIsNone(feel.lowest(doc(values=hole), "2026-12-26", 6, at(5, 40)))
        self.assertIsNone(feel.lowest(doc(values={**hole, 14: None}), "2026-12-26", 6, at(5, 40)))
        self.assertIsNone(feel.lowest(doc(fetched=at(5, d=25)), "2026-12-26", 6, at(5, 40)))
        self.assertIsNone(feel.lowest(None, "2026-12-26", 6, at(5, 40)))

    def test_period_of_lowest_hour(self):
        for hour, name in ((0, "凌晨"), (4, "凌晨"), (5, "清晨"), (8, "清晨"), (9, "上午"), (10, "上午"),
                           (11, "中午"), (13, "中午"), (14, "下午"), (15, "下午"), (16, "傍晚"),
                           (18, "傍晚"), (19, "晚上"), (23, "晚上")):
            d = doc(values={**{h: 9.0 for h in range(24)}, hour: 2.0})
            self.assertEqual(feel.lowest(d, "2026-12-26", 0, at(5, 40)), (2, name), hour)

    def test_tie_takes_earliest_hour(self):
        d = doc(values={**{h: 9.0 for h in range(24)}, 18: 3.7, 19: 3.7, 20: 3.7})
        self.assertEqual(feel.lowest(d, "2026-12-26", 6, at(5, 40)), (4, "傍晚"))

    def test_word_needs_cold_level_and_low_value(self):
        self.assertEqual(feel.phrase((3, "清晨"), 10), "清晨體感約 3° 嚴寒（模式估算）")
        self.assertEqual(feel.phrase((6, "清晨"), 12), "清晨體感約 6° 嚴寒（模式估算）")
        self.assertEqual(feel.phrase((7, "清晨"), 12), "清晨體感約 7° 寒冷（模式估算）")
        self.assertEqual(feel.phrase((11, "清晨"), 10), "清晨體感約 11°（模式估算）")
        self.assertEqual(feel.phrase((3, "清晨"), 13), "清晨體感約 3°（模式估算）")    # 只到大陸冷氣團
        self.assertEqual(feel.phrase((3, "清晨"), None), "清晨體感約 3°（模式估算）")


class Reports(unittest.TestCase):
    def test_morning_line(self):
        self.assertEqual(feel.today_line(forecast(), doc(), at(5, 40), 11),
                         "竹東今天 8–11°，清晨體感約 3° 嚴寒（模式估算）")

    def test_morning_omits_whole_line(self):
        self.assertIsNone(feel.today_line(forecast(), None, at(5, 40), 11))
        self.assertIsNone(feel.today_line({}, doc(), at(5, 40), 11))
        stale = forecast()
        stale["hourly"]["stale"] = True
        self.assertIsNone(feel.today_line(stale, doc(), at(5, 40), 11))

    def build(self, felt):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        out, st = os.path.join(t.name, "data"), os.path.join(t.name, "m")
        os.makedirs(out)
        morning.dump(os.path.join(out, "forecast.json"), forecast())
        if felt:
            morning.dump(os.path.join(out, "feel.json"), felt)
        seen = {}

        def draw(path, *a, **kw):
            seen.update(kw)
            open(path, "wb").write(b"x")
        self.assertTrue(morning.build(out, st, at(6, 10), "auto", "k", get_records=lambda: records("2026-12-26"),
                                      chart=lambda *a: None, draw=draw))
        return seen, morning.load(os.path.join(st, "state.json"))

    def test_morning_build_passes_line_or_nothing(self):
        seen, state = self.build(doc())
        self.assertEqual(seen["home"], "竹東今天 8–11°，清晨體感約 3° 嚴寒（模式估算）")
        self.assertEqual(state["home"], seen["home"])
        seen, state = self.build(None)
        self.assertNotIn("home", seen)
        self.assertIsNone(state["home"])

    def evening(self, felt):
        def get(*a):
            raise RuntimeError("offline")
        return evening.compose(forecast("2026-12-27"), at(19, 0), "k", get, felt)[0]

    def test_evening_temperature_line(self):
        text = self.evening(doc("2026-12-27", fetched=at(18, 30)))
        self.assertIn("氣溫 8–11°，溫差 3°，清晨體感約 3° 嚴寒（模式估算）\n", text)
        self.assertEqual(text.count("體感約"), 1)
        self.assertTrue(text.endswith("資料：中央氣象署；體感：Open-Meteo 模式（CC BY 4.0）"))

    def test_evening_without_feel(self):
        text = self.evening(None)
        self.assertIn("氣溫 8–11°，溫差 3°\n", text)
        self.assertNotIn("體感", text)
        self.assertTrue(text.endswith("資料：中央氣象署"))


if __name__ == "__main__":
    unittest.main()
