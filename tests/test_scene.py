"""2026-12-24 第二輪校準：自繪天氣示意、結論行去重、五區體感詞分化。"""
import os, sys, unittest
from datetime import datetime, timedelta
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import fetch, insights, morning, scene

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


class Icons(unittest.TestCase):
    def test_same_center_line_and_height(self):
        from PIL import Image, ImageChops
        for k in ("sun", "cloud", "suncloud", "rain", "sunrain"):
            img = Image.new("RGB", (300, 300), "#FFFFFF")
            morning.icon(img, 150, 150, k)
            _, top, _, bottom = ImageChops.difference(img, Image.new("RGB", img.size, "#FFFFFF")).getbbox()
            self.assertLessEqual(bottom - top, morning.ICON_H, k)
            self.assertAlmostEqual((top + bottom) / 2, 150, delta=2, msg=k)


class Headline(unittest.TestCase):
    """去重：結論行只講明天轉涼與分級，今日天氣與溫度只在五區格。"""
    days = [{"date": "2026-12-25", "hi": 22}, {"date": "2026-12-26", "hi": 15}]

    def test_cooling_and_grade_only(self):
        self.assertEqual(insights.morning_headline(self.days, "2026-12-25", {"2026-12-26": 12.0}),
                         "明天明顯轉涼，竹東高溫降約 7°，台北低溫 12°（預報達強烈大陸冷氣團）。")

    def test_grade_without_cooling(self):
        self.assertTrue(insights.morning_headline([], "2026-12-25", {"2026-12-26": 12.0}).startswith("明天台北低溫 12°"))

    def test_nothing_to_say(self):
        self.assertIsNone(insights.morning_headline([], "2026-12-25", {"2026-12-26": 18.0}))


class HomeLine(unittest.TestCase):
    fc = {"hourly": {"ok": True, "data": {
        "溫度": [{"t": f"2026-12-25T{h:02d}:00:00+08:00", "Temperature": v} for h, v in ((6, "15"), (12, "22"), (15, "21"))],
        "3小時降雨機率": [{"t": f"2026-12-25T{h:02d}:00:00+08:00", "ProbabilityOfPrecipitation": v}
                     for h, v in ((6, "20"), (12, "70"), (18, "30"))]}}}

    def test_temps_and_rain_by_slot(self):
        self.assertEqual(morning.home_today(self.fc, "2026-12-25"), "竹東 15–22°｜降雨 上午20 下午70 晚上30%")

    def test_stale_or_missing_writes_nothing(self):
        self.assertIsNone(morning.home_today({}, "2026-12-25"))
        self.assertIsNone(morning.home_today({"hourly": {**self.fc["hourly"], "stale": True}}, "2026-12-25"))
        self.assertIsNone(morning.home_today(self.fc, "2026-12-26"))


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
