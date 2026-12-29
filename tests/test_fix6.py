"""修正包6：預警降雨回退縣市、用詞校準、結論行邊距、溫度口徑標示。"""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import insights

try:
    from PIL import Image, ImageDraw
    import morning
    HAS_PIL = True
except Exception:
    HAS_PIL = False


def has_font():
    try:
        morning.font(20, "Bold"); return True
    except Exception:
        return False


class CountyPopFallback(unittest.TestCase):
    DAYS = [
        {"date": "2026-12-17", "lo": 17, "hi": 24, "pop": 20},
        {"date": "2026-12-18", "lo": 17, "hi": 26, "pop": 30},
        {"date": "2026-12-19", "lo": 15, "hi": 23, "pop": 90},
        {"date": "2026-12-20", "lo": 11, "hi": 16, "pop": None},  # 鄉鎮一週缺值
    ]

    def test_1220_rain_via_county(self):
        w = insights.early_warning(self.DAYS, county_pops={"2026-12-20": 80})
        item = [i for i in w["items"] if i["date"] == "2026-12-20"][0]
        self.assertIn("降雨機率升至 80%", item["text"])
        self.assertNotIn("帶傘", item["text"])
        self.assertIn("降雨機率升至", item["text"])

    def test_no_county_no_rain(self):
        w = insights.early_warning(self.DAYS)
        item = [i for i in w["items"] if i["date"] == "2026-12-20"][0]
        self.assertNotIn("降雨機率", item["text"])


class ComfortCalibration(unittest.TestCase):
    def test_1217_not_comfortable_warm(self):
        # 12/17 竹苗 19-24°、濕度 89%、降雨 20% → 稍涼，不是舒適溫暖
        self.assertEqual(insights.comfort_phrase(24, 19, pop=20, rh=89, wx="多雲"), "稍涼")
        # 首頁竹東 17-24°、濕度 94% → 稍涼
        self.assertEqual(insights.comfort_phrase(24, 17, pop=20, rh=94, wx="多雲"), "稍涼")

    def test_15_17_slightly_cool_wet_cool(self):
        self.assertEqual(insights.comfort_phrase(25, 15, pop=0, rh=60, wx="晴"), "稍涼")
        self.assertEqual(insights.comfort_phrase(21, 16, pop=50, rh=90, wx="短暫陣雨"), "濕涼")

    def test_truly_comfortable_still_comfortable(self):
        self.assertEqual(insights.comfort_phrase(26, 21, pop=0, rh=60, wx="晴"), "舒適溫暖")


class HeadlineScope(unittest.TestCase):
    def test_town_vs_region_scope(self):
        regs = [{"name": "竹、苗", "lo": 17, "hi": 24, "pops": [20], "wx": ["多雲"], "rh": 94}]
        self.assertIn("竹東稍涼，17-24°", insights.headline(regs, scope="竹東"))
        self.assertIn("竹苗", insights.headline(regs))


@unittest.skipUnless(HAS_PIL and has_font(), "缺 Pillow/字型")
class HeadlineMargin(unittest.TestCase):
    def test_1217_line_leaves_margin(self):
        text = "東北季風影響；竹苗稍涼，19-24°。今日最大雨量約 30mm（東北部）・雨勢：多"
        d = ImageDraw.Draw(Image.new("RGB", (1080, 10)))
        size, lines = morning.fit_headline(d, text)
        self.assertEqual("".join(lines), text)
        self.assertGreaterEqual(size, 22)
        for ln in lines:
            self.assertLessEqual(d.textlength(ln, font=morning.font(size, "Bold")), 1000)

    def test_1218_line_two_lines_not_tiny(self):
        text = "東北季風影響；竹苗稍涼，19-25°。今日累積雨量最大約 40mm（主要降雨區：東北部）・雨勢：多"
        d = ImageDraw.Draw(Image.new("RGB", (1080, 10)))
        size, lines = morning.fit_headline(d, text)
        self.assertEqual("".join(lines), text)
        self.assertGreaterEqual(size, 22)          # 舊版縮到約 17pt
        self.assertLessEqual(len(lines), 2)

    def test_very_long_wraps_not_truncates(self):
        text = ("鋒面通過後東北季風明顯增強，北部及東半部整天濕涼有雨，沿海空曠地區留意強陣風，"
                "中南部日夜溫差大，週末另一波冷空氣南下，低溫下探十一度，降雨機率升至九成，"
                "請提前準備保暖衣物與雨具，出門記得帶傘並留意路況。今日最大雨量約 50mm（東北部）・雨勢：強")
        d = ImageDraw.Draw(Image.new("RGB", (1080, 10)))
        size, lines = morning.fit_headline(d, text)
        self.assertEqual("".join(lines), text)
        self.assertGreaterEqual(len(lines), 2)
        for ln in lines:
            self.assertLessEqual(d.textlength(ln, font=morning.font(size, "Bold")), 1000)


if __name__ == "__main__":
    unittest.main()
