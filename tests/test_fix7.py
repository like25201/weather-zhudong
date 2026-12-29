"""修正包7（方案A2）：分布/展望大字版。Liu 最想改的是氣溫底下那行字。"""
import os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import insights

def day(date, lo, hi, pop):
    return {"date": date, "lo": lo, "hi": hi, "pop": pop}

class TestA2Sizes(unittest.TestCase):
    def test_subtext_ratios(self):
        self.assertGreaterEqual(insights.DIST_WX_PT / insights.DIST_TEMP_PT, 0.68)
        self.assertGreaterEqual(insights.OUT_HOME_RAIN_PT / insights.OUT_HOME_TEMP_PT, 0.82)
        self.assertGreaterEqual(insights.OUT_REGION_PT, 36)

    def test_region_lines_no_data(self):
        regions = [("北、桃", [day("2026-12-21", None, None, None)]),
                   ("竹、苗", [day("2026-12-21", None, None, None)])]
        self.assertEqual(insights._outlook_region_lines(regions, "2026-12-21"),
                         ["各區：預報未涵蓋（無資料）"])
        regions[0][1][0].update(lo=14, hi=17, pop=90)
        lines = insights._outlook_region_lines(regions, "2026-12-21")
        self.assertIn("北桃14-17° 雨90%", lines[0])
        self.assertIn("竹苗無資料", lines[0])

class TestA2Render(unittest.TestCase):
    def setUp(self):
        try:
            insights._font(20)
        except Exception:
            self.skipTest("缺 Noto Sans CJK 字型，畫圖測試跳過")

    def test_render_taller_than_old(self):
        names = ("北、桃", "竹、苗", "中～嘉", "南高屏", "基、宜", "花、東")
        periods = [(p, [{"name": n, "temp": 20, "wx": "短暫陣雨"} for n in names])
                   for p in ("清晨", "中午", "傍晚", "深夜")]
        zhudong = [day(f"2026-12-{d}", 11, 16, 90) for d in range(17, 24)]
        region = [day(f"2026-12-{d}", 19, 24, 20) for d in range(17, 21)] + \
                 [day(f"2026-12-{d}", None, None, None) for d in range(21, 24)]
        rd = [("竹東", zhudong)] + [(n, region) for n in names]
        with tempfile.TemporaryDirectory() as td:
            dp, op = os.path.join(td, "d.jpg"), os.path.join(td, "o.jpg")
            self.assertTrue(insights.render_distribution(dp, periods, "12/17 07:24 產圖"))
            self.assertTrue(insights.render_outlook(op, rd, "12/17 07:24 產圖",
                                                    ["12-20 高溫降約 7°"]))
            from PIL import Image
            with Image.open(dp) as img:
                self.assertEqual(img.width, 1080)
                self.assertGreater(img.height, 1400)   # 舊版四時段約 1000
            with Image.open(op) as img:
                self.assertEqual(img.width, 1080)
                self.assertGreater(img.height, 2000)   # 一天一列大卡，頁面變長
if __name__ == "__main__":
    unittest.main()
