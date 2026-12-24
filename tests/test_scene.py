"""2026-12-24 第二輪校準：自繪天氣示意、概況一行、五區體感詞分化。"""
import os, sys, unittest
from datetime import datetime, timedelta
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import fetch, morning, scene

NOW = datetime(2026, 12, 25, 5, 45, tzinfo=fetch.TPE)
NE = [{"name": f"s{i}", "lat": 25.0, "lon": 121.5, "wdir": 45, "wind": 6, "pres": 1027.0, "gust": 12} for i in range(24)]


def reg(name, lo, hi, pops=(10, 10, 10), wx=("多雲",), rh=70):
    return {"name": name, "lo": lo, "hi": hi, "pops": list(pops), "wx": list(wx), "rh": rh}


class Sketch(unittest.TestCase):
    regs = [reg("北、桃", 14, 18, (40, 30, 30)), reg("竹、苗", 15, 20)]

    def test_draws_only_supported_elements(self):
        f = scene.facts(self.regs, NE, NOW - timedelta(minutes=20), "鋒面通過。", NOW)
        self.assertTrue(f["wind"] and f["windward"] and f["front"])
        self.assertEqual(f["pressure"], 1027.0)
        self.assertEqual(f["pops"], {"北、桃": 40, "竹、苗": 10})

    def test_stale_or_missing_observations_draw_nothing(self):
        for stations, t in ((NE, NOW - timedelta(hours=3)), ([], NOW), (NE, None)):
            f = scene.facts(self.regs, stations, t, "", NOW)
            self.assertFalse(f["windward"] or f["front"])
            self.assertIsNone(f["wind"])
            self.assertIsNone(f["pressure"])

    def test_no_rain_streaks_when_north_is_dry(self):
        f = scene.facts([reg("北、桃", 14, 18, (20, 20, 20))], NE, NOW, "", NOW)
        self.assertFalse(f["windward"])

    def test_draw(self):
        from PIL import Image
        img = Image.new("RGB", (1080, 900), "#FFFFFF")
        f = scene.facts(self.regs, NE, NOW, "鋒面通過。", NOW)
        self.assertEqual(scene.draw(img, (0, 84), f, morning.font), ["outline", "rain", "wind", "pops", "pressure", "front"])
        self.assertTrue(scene.rings())


class Brief(unittest.TestCase):
    def test_one_line(self):
        t = lambda h: f"2026-12-25T{h:02d}:00:00+08:00"
        data = {"新竹縣": {"天氣現象": [{"t": t(6), "Weather": "多雲"}, {"t": t(18), "Weather": "陰"}],
                          "3小時降雨機率": [{"t": t(6), "ProbabilityOfPrecipitation": "10"}, {"t": t(12), "ProbabilityOfPrecipitation": "30"}],
                          "相對濕度": [{"t": t(6), "RelativeHumidity": "88"}, {"t": t(12), "RelativeHumidity": "65"}]}}
        self.assertEqual(morning.county_brief(data, "2026-12-25"), "新竹縣 多雲轉陰｜降雨 早10 午30 晚–%｜濕度 65–88%")
        self.assertIsNone(morning.county_brief({}, "2026-12-25"))


class Phrase(unittest.TestCase):
    def test_wide_range_and_comfort(self):
        self.assertEqual(morning.phrase(reg("x", 15, 22)), "溫差稍大")
        self.assertEqual(morning.phrase(reg("x", 18, 23)), "涼爽舒適")
        self.assertEqual(morning.phrase(reg("x", 16, 21)), "稍涼")

    def test_keeps_original_word_when_wet_cold_or_mild_night(self):
        self.assertEqual(morning.phrase(reg("x", 15, 23, (50, 10, 10))), "濕涼")
        self.assertNotEqual(morning.phrase(reg("x", 12, 20)), "溫差稍大")
        self.assertNotEqual(morning.phrase(reg("x", 22, 30)), "溫差稍大")
        self.assertNotEqual(morning.phrase(reg("x", 18, 23, rh=85)), "涼爽舒適")


if __name__ == "__main__":
    unittest.main()
