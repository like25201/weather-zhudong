import json, os, sys, tempfile, unittest
from datetime import datetime
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import fetch, morning

at = lambda h, m=0, d=10: datetime(2026, 12, d, h, m, tzinfo=fetch.TPE)
ENV = {"LINE_TOKEN": "t", "LINE_USER_ID": "u", "SITE_URL": "https://x.invalid/"}


def records(day="2026-12-10"):
    def el(name, key, vals, k="DataTime"):
        return {"ElementName": name, "Time": [{k: f"{day}T{h:02d}:00:00+08:00", "ElementValue": [{key: v}]} for h, v in vals]}
    locs = [{"LocationName": c, "WeatherElement": [
        el("溫度", "Temperature", [(6, "20"), (12, "26")]),
        el("3小時降雨機率", "ProbabilityOfPrecipitation", [(6, "30"), (12, "70"), (18, "-")], "StartTime"),
        el("天氣現象", "Weather", [(6, "陰")], "StartTime")]} for _, cs in morning.REGIONS for c in cs]
    return {"Locations": [{"Location": locs}]}


class Morning(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.out, self.st = os.path.join(t.name, "data"), os.path.join(t.name, "m")
        os.makedirs(self.out)

    def maps(self, issued):
        morning.dump(os.path.join(self.out, "typhoon.json"), {"maps": {"data": [{"label": "0–12 小時", "file": "qpf/0.png", "issued": issued}]}})

    def build(self, now, mode="auto", recs=None):
        return morning.build(self.out, self.st, now, mode, "k", get_records=lambda: recs or records(f"{now:%Y-%m-%d}"),
                             chart=lambda *a: None, draw=lambda p, *a: open(p, "wb").write(b"x"))

    def send(self, now, mode="auto", ok=True):
        return morning.push(self.st, now, mode, ENV, sender=lambda *a: ok)

    def test_rain_map_picks_12h_not_6h(self):
        # 6h 圖加入後，早報雨量圖仍要精確取 "0–12 小時"，不能誤取 "0–6 小時"。
        morning.dump(os.path.join(self.out, "typhoon.json"), {"maps": {"data": [
            {"label": "0–6 小時", "file": "qpf/4.png", "issued": "2026-12-10T05:00:00+08:00"},
            {"label": "0–12 小時", "file": "qpf/0.png", "issued": "2026-12-10T04:55:00+08:00"},
        ]}})
        path, issued, fresh = morning.rain_map(self.out, at(5, 40))
        self.assertTrue(path.endswith("qpf/0.png"))
        self.assertEqual(issued.hour, 4)

    def test_aggregate_missing_is_none(self):
        r = morning.regions({"臺北市": morning.county_summary(morning.counties(records())["臺北市"], "2026-12-10")})
        self.assertEqual(r[0]["pops"], [30, 70, None])
        self.assertIsNone(r[1]["hi"])

    def test_outside_window_nothing(self):
        for h, m in ((5, 30), (8, 0), (23, 0)):
            self.assertFalse(self.build(at(h, m)))

    def test_wait_then_fallback(self):
        self.maps("2026-12-09T23:00:00+08:00")
        self.assertFalse(self.build(at(5, 40)))
        self.assertTrue(self.build(at(6, 10)))

    def test_send_once_and_retry(self):
        self.maps("2026-12-10T04:55:00+08:00")
        self.assertTrue(self.build(at(5, 40)))
        self.assertFalse(self.send(at(5, 42), ok=False))
        self.assertFalse(self.build(at(5, 50)))
        self.assertTrue(self.send(at(5, 52)))
        self.assertFalse(self.send(at(6, 0)))
        self.assertTrue(morning.publish(self.out, self.st, at(12)).startswith("morning-20261210-0540"))
        self.assertIsNone(morning.publish(self.out, self.st, at(1, d=11)))

    def test_preview_never_sends_and_is_redone(self):
        self.assertTrue(self.build(at(1), "preview"))
        self.assertFalse(self.send(at(1), "preview"))
        self.assertFalse(self.send(at(5, 50)))
        self.assertTrue(self.build(at(6, 20)))

    def test_early_manual_send_does_not_block_schedule(self):
        self.maps("2026-12-10T04:55:00+08:00")
        self.build(at(1), "send")
        self.assertTrue(self.send(at(1), "send"))
        self.assertTrue(self.build(at(5, 40)))
        self.assertTrue(self.send(at(5, 41)))

    def test_preview_in_window_does_not_skip_wait(self):
        self.build(at(5, 45), "preview")
        self.assertFalse(self.send(at(5, 50)))
        self.assertFalse(self.build(at(5, 50)))     # 雨量圖未更新，繼續等
        self.assertTrue(self.build(at(6, 10)))

    def test_real_render(self):
        try:
            import PIL  # noqa
        except ImportError:
            self.skipTest("沒有 Pillow")
        if not os.path.exists("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"):
            self.skipTest("沒有字型")
        p = os.path.join(self.out, "a.jpg")
        morning.render(p, at(6), morning.regions({}), "x")
        self.assertGreater(os.path.getsize(p), 10000)

    def test_incomplete_data_raises(self):
        with self.assertRaises(ValueError):
            self.build(at(9), "preview", recs={"Locations": []})


if __name__ == "__main__":
    unittest.main()
