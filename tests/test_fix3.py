"""修正包3測試：預警措辭分級、七日展望、機率100%「最高」標籤避讓。"""
import os, sys, tempfile, unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import insights, morning

TPE = timezone(timedelta(hours=8))


def day(date, lo, hi, pop):
    return {"date": date, "lo": lo, "hi": hi, "pop": pop, "rh": 80, "wx": []}


class TestWarningWording(unittest.TestCase):
    def test_low_temp_only_no_rain_mention(self):
        # 2026-12-16 實測情境：低溫13°、降雨機率20% → 只講低溫，不提降雨
        days = [day("2026-12-15", 16, 21, 10), day("2026-12-16", 13, 25, 20)]   # 20270101-01：前一天已 13° 就不重推
        warn = insights.early_warning(days)
        self.assertIsNotNone(warn)
        self.assertIn("低溫約 13°", warn["text"])
        self.assertNotIn("降雨", warn["text"])
        self.assertNotIn("帶傘", warn["text"])

    def test_cold_and_rain_mentions_both(self):
        # 12/19-20 型情境：低溫13°＋降雨機率80% → 低溫與降雨機率都講、不提帶傘
        days = [day("2026-12-17", 16, 24, 20), day("2026-12-18", 16, 23, 40),
                day("2026-12-19", 13, 19, 80)]
        warn = insights.early_warning(days)
        self.assertIn("12/19", warn["text"])
        self.assertIn("低溫約 13°", warn["text"])
        self.assertNotIn("帶傘", warn["text"])
        self.assertIn("降雨機率升至", warn["text"])
        self.assertIn("降雨機率升至 80%", warn["text"])

    def test_drop_only_mentions_drop(self):
        days = [day("2026-12-15", 18, 27, 10), day("2026-12-16", 17, 22, 10)]
        warn = insights.early_warning(days)
        self.assertIn("高溫降約 5°", warn["text"])
        self.assertNotIn("添衣", warn["text"])
        self.assertNotIn("帶傘", warn["text"])

    def test_rain_only_no_warmth(self):
        days = [day("2026-12-15", 19, 26, 10), day("2026-12-16", 19, 25, 70)]
        warn = insights.early_warning(days)
        self.assertNotIn("帶傘", warn["text"])
        self.assertIn("降雨機率升至", warn["text"])
        self.assertNotIn("保暖", warn["text"])

    def test_calm_none(self):
        days = [day("2026-12-15", 18, 26, 10), day("2026-12-16", 18, 25, 20)]
        self.assertIsNone(insights.early_warning(days))


class TestOutlook7(unittest.TestCase):
    def test_region_days_seven_with_missing_marked(self):
        now = datetime(2026, 12, 15, 5, 42, tzinfo=TPE)
        out = morning.outlook_region_days({}, now)   # 無縣市資料：七日全明標缺值
        self.assertEqual(len(out), 6)
        for _, days in out:
            self.assertEqual(len(days), 7)
            self.assertEqual(days[0]["date"], "2026-12-15")
            self.assertEqual(days[-1]["date"], "2026-12-21")
            self.assertTrue(all(d["lo"] is None and d["pop"] is None for d in days))

    def test_render_seven_cols_if_fonts(self):
        try:
            insights._font(20)
        except Exception:
            self.skipTest("缺 Noto Sans CJK 字型，畫圖測試跳過")
        zhudong = [day(f"2026-12-{d}", 14, 21, 20) for d in range(15, 22)]
        region = [day(f"2026-12-{d}", 16, 21, 10) for d in range(15, 19)] + \
                 [day(f"2026-12-{d}", None, None, None) for d in range(19, 22)]
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "o.jpg")
            self.assertTrue(insights.render_outlook(
                path, [("竹東", zhudong), ("竹、苗", region)], "12/15 05:42 產圖"))
            from PIL import Image
            with Image.open(path) as img:
                self.assertEqual(img.width, 1080)


class TestPeakLabel(unittest.TestCase):
    def test_100pct_inside_bar(self):
        y, fill = morning.peak_label(85, 1080)      # 100% → h=85
        self.assertEqual(fill, "#FFFFFF")
        self.assertGreater(y, 1080 - 85)            # 在長條範圍內，不壓上方圖示
        self.assertLess(y, 1080)

    def test_low_peak_above_bar(self):
        y, fill = morning.peak_label(34, 1080)      # 40%
        self.assertEqual(fill, morning.RED)
        self.assertEqual(y, 1080 - 34 - 46)


if __name__ == "__main__":
    unittest.main()
