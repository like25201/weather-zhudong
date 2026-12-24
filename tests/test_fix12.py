"""2026-12-23 判讀校準包：冷空氣分級（台北預報低溫）、五區體感詞分化、判讀字級，以及迴歸（標題不截斷、降雨機率口徑、分布圖成組）。"""
import os, re, sys, unittest
from datetime import datetime
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
sys.path.insert(0, os.path.dirname(__file__))
import fetch, insights, morning

TPE = fetch.TPE


def day(date, lo, hi, pop=10):
    return {"date": date, "lo": lo, "hi": hi, "pop": pop, "rh": 70, "wx": ["多雲"]}


def reg(lo, hi, pops=(10, 10, 10)):
    return {"name": "竹、苗", "lo": lo, "hi": hi, "pops": list(pops), "wx": ["多雲"], "rh": 70}


class ColdLevel(unittest.TestCase):
    def test_boundaries(self):
        L = insights.cold_level
        self.assertEqual(L(10.0), "寒流")
        self.assertEqual(L(9.9), "寒流")
        self.assertEqual(L(10.1), "強烈大陸冷氣團")
        self.assertEqual(L(12.0), "強烈大陸冷氣團")
        self.assertEqual(L(12.1), "大陸冷氣團")
        self.assertEqual(L(14.0), "大陸冷氣團")
        self.assertIsNone(L(14.1))
        self.assertIsNone(L(None))
        self.assertIsNone(L("-"))
        self.assertEqual(L("12"), "強烈大陸冷氣團")        # 氣象署數值多是字串

    def test_taipei_lows_from_weekly(self):
        weekly = {"最低溫度": [{"t": "2026-12-24T06:00:00+08:00", "MinTemperature": "11"},
                               {"t": "2026-12-24T18:00:00+08:00", "MinTemperature": "12"}]}
        self.assertEqual(insights.taipei_lows(weekly), {"2026-12-24": 11.0})
        self.assertEqual(insights.taipei_lows({}), {})


class Headline(unittest.TestCase):
    days = [day("2026-12-23", 17, 24), day("2026-12-24", 11, 17)]

    def test_grade_attached_to_cooling_clause(self):
        h = insights.headline([reg(17, 24)], None, "", scope="竹東", days=self.days, today_iso="2026-12-23",
                              taipei={"2026-12-24": 11.0})
        self.assertIn("明天明顯轉涼，竹東高溫降約 7°，台北低溫 11°（預報達強烈大陸冷氣團）", h)

    def test_no_taipei_only_says_cooling_no_grade(self):
        h = insights.headline([reg(17, 24)], None, "", scope="竹東", days=self.days, today_iso="2026-12-23")
        self.assertIn("明天明顯轉涼", h)
        for name in ("寒流", "大陸冷氣團", "台北"):
            self.assertNotIn(name, h)
        h = insights.headline([reg(17, 24)], None, "", scope="竹東", days=self.days, today_iso="2026-12-23", taipei={})
        self.assertNotIn("冷氣團", h)

    def test_local_low_never_grades(self):
        # 竹東低溫 8°（遠低於 10）但沒有台北資料：不能拿來定級
        days = [day("2026-12-23", 9, 20), day("2026-12-24", 8, 14)]
        h = insights.headline([reg(9, 20)], None, "", scope="竹東", days=days, today_iso="2026-12-23")
        self.assertNotIn("寒流", h)
        # 台北 15°（>14）：就算竹東很冷也不定級
        h = insights.headline([reg(9, 20)], None, "", scope="竹東", days=days, today_iso="2026-12-23", taipei={"2026-12-24": 15.0})
        self.assertNotIn("冷氣團", h); self.assertNotIn("寒流", h)

    def test_grade_without_big_drop(self):
        days = [day("2026-12-23", 12, 17), day("2026-12-24", 9, 16)]
        h = insights.headline([reg(12, 17)], None, "", scope="竹東", days=days, today_iso="2026-12-23",
                              taipei={"2026-12-23": 13.0, "2026-12-24": 9.0})
        self.assertIn("明天台北低溫 9°（預報達寒流）", h)       # 今天 13、明天 9：取較低的那天


class Warning(unittest.TestCase):
    days = [day("2026-12-23", 17, 24), day("2026-12-24", 13, 20), day("2026-12-25", 16, 22)]

    def test_grade_in_warning(self):
        w = insights.early_warning(self.days, taipei={"2026-12-24": 10.0})
        self.assertIsNotNone(w)
        self.assertIn("台北低溫 10°（預報達寒流）", w["text"])
        self.assertIn("低溫約 13°", w["text"])               # 竹東低溫只寫當地溫度
        self.assertIn("注意保暖", w["text"])

    def test_no_taipei_no_grade(self):
        w = insights.early_warning(self.days)
        self.assertIsNotNone(w)                             # 竹東低溫 ≤15 本來就會預警
        for name in ("寒流", "大陸冷氣團", "台北"):
            self.assertNotIn(name, w["text"])

    def test_taipei_alone_triggers_with_grade(self):
        days = [day("2026-12-23", 18, 24), day("2026-12-24", 17, 23), day("2026-12-25", 17, 23)]
        self.assertIsNone(insights.early_warning(days))
        w = insights.early_warning(days, taipei={"2026-12-24": 14.0})
        self.assertIn("台北低溫 14°（預報達大陸冷氣團）", w["text"])
        self.assertIsNone(insights.early_warning(days, taipei={"2026-12-24": 14.1}))


class TaipeiSource(unittest.TestCase):
    def test_stale_or_failed_ignored(self):
        data = {"最低溫度": [{"t": "2026-12-24T06:00:00+08:00", "MinTemperature": "11"}]}
        self.assertEqual(morning.taipei_lows_from({"taipei": {"ok": True, "data": data}}), {"2026-12-24": 11.0})
        self.assertEqual(morning.taipei_lows_from({"taipei": {"ok": True, "stale": True, "data": data}}), {})
        self.assertEqual(morning.taipei_lows_from({"taipei": {"ok": False, "data": None}}), {})
        self.assertEqual(morning.taipei_lows_from({}), {})
        self.assertEqual(morning.taipei_lows_from(None), {})

    def test_fetch_passes_taipei_to_insights(self):
        weekly = {"最低溫度": [{"t": "2026-12-23T06:00:00+08:00", "MinTemperature": "17"}, {"t": "2026-12-24T06:00:00+08:00", "MinTemperature": "13"}],
                  "最高溫度": [{"t": "2026-12-23T06:00:00+08:00", "MaxTemperature": "24"}, {"t": "2026-12-24T06:00:00+08:00", "MaxTemperature": "17"}]}
        tp = {"最低溫度": [{"t": "2026-12-24T06:00:00+08:00", "MinTemperature": "11"}]}
        out = fetch.town_insights(weekly, None, tp)
        self.assertIn("台北低溫 11°（預報達強烈大陸冷氣團）", out["headline"])
        self.assertNotIn("台北", fetch.town_insights(weekly, None, None)["headline"])
        self.assertEqual(fetch._fresh_data({"ok": True, "stale": True, "data": tp}), None)
        self.assertEqual(fetch._fresh_data({"ok": False, "data": None}), None)
        self.assertEqual(fetch._fresh_data({"ok": True, "data": tp}), tp)


class Phrase(unittest.TestCase):
    def test_differentiated_by_humidity_and_range(self):
        P = insights.comfort_phrase
        self.assertEqual(P(17, 11, pop=10, rh=60, wx="晴"), "夜晨寒冷")      # 乾、低溫 ≤12、日夜溫差 ≥5
        self.assertEqual(P(13, 11, pop=10, rh=60, wx="晴"), "乾冷")          # 乾但日夜溫差小
        self.assertEqual(P(17, 11, pop=10, rh=88, wx="多雲"), "濕冷")        # 濕
        self.assertEqual(P(17, 14, pop=10, rh=60, wx="晴"), "乾冷")
        self.assertEqual(P(22, 16, pop=10, rh=60, wx="晴"), "稍涼")          # 15–17° 仍寫稍涼（12/17 校準不變）

    def test_five_regions_not_all_same(self):
        regs = [{"lo": 11, "hi": 17, "pops": [10], "wx": ["晴"], "rh": 60},
                {"lo": 12, "hi": 15, "pops": [60], "wx": ["雨"], "rh": 90},
                {"lo": 13, "hi": 16, "pops": [10], "wx": ["多雲"], "rh": 85},
                {"lo": 15, "hi": 22, "pops": [10], "wx": ["晴"], "rh": 60},
                {"lo": 13, "hi": 14, "pops": [10], "wx": ["晴"], "rh": 55}]
        words = {insights.region_phrase(r) for r in regs}
        self.assertGreaterEqual(len(words), 3, words)


class Panel(unittest.TestCase):
    def test_judgement_font_not_smaller_than_distribution_numbers(self):
        src = open(os.path.join(os.path.dirname(morning.__file__), "morning.py"), encoding="utf-8").read()
        m = re.search(r'd\.text\(\(bx, base - h - 16\)[^\n]*else (\d+), "Bold"', src)
        self.assertTrue(m)
        self.assertGreaterEqual(morning.JUDGE_PT, int(m.group(1)))
        self.assertGreaterEqual(morning.JUDGE_PT, 24)

    def test_longest_home_sentences_are_not_dropped(self):
        # 放大字級後整句放不下會被捨掉，判讀面板就無聲消失
        from PIL import Image, ImageDraw
        d = ImageDraw.Draw(Image.new("RGB", (10, 10)))
        for s in ("鋒面通過轉濕冷：12–18 時，竹東降雨機率 100%", "乾冷轉晴：竹東降雨機率 20%、濕度 75%、低溫 16°"):
            self.assertEqual(len(morning.judgement_lines(d, [s])), 1, s)

    def test_panel_stays_below_sketch(self):
        # 2026-12-24 裁決：判讀最多兩行，面板不得蓋到示意圖元素（scene.SAFE_BOTTOM）
        import scene
        h = morning.JUDGE_HEAD + morning.JUDGE_LINE * morning.JUDGE_MAX + 6
        self.assertGreaterEqual(scene.H - h, scene.SAFE_BOTTOM)

    def test_panel_two_lines_one_sentence_each(self):
        from PIL import Image, ImageDraw
        img = Image.new("RGB", (1080, 900), "#9fb8d0"); d = ImageDraw.Draw(img)
        sents = ["冷高壓偏強：氣壓 1027 hPa、東北風", "鋒面通過轉濕冷：09–15 時，降雨機率 80%、風向轉北", "東北季風迎風面短暫雨：北桃降雨機率 40%、24 站偏北風"]
        lines = morning.judgement_lines(d, sents)
        self.assertEqual(len(lines), 2)
        for line, s in zip(lines, sents):                        # 照重要順序、一行一句
            self.assertTrue(line.startswith("・" + s.split("：")[0] + "："), line)
            self.assertLessEqual(d.textlength(line, font=morning.font(morning.JUDGE_PT, "Bold")), morning.SW - 32)
        morning.draw_judgement(img, d, sents)                    # 不得丟例外


class Regression(unittest.TestCase):
    def test_headline_not_truncated_with_cold_clause(self):
        from PIL import Image, ImageDraw
        d = ImageDraw.Draw(Image.new("RGB", (1080, 10)))
        text = ("東北季風影響；竹東稍涼，17-24°；明天明顯轉涼，竹東高溫降約 7°，台北低溫 11°（預報達強烈大陸冷氣團）。"
                "今日最大雨量約 30mm（東北部）・雨勢：多")
        size, lines = morning.fit_headline(d, text)
        self.assertGreaterEqual(size, 20)
        self.assertEqual("".join(lines), text)                                       # 一字不少
        for ln in lines:
            self.assertLessEqual(d.textlength(ln, font=morning.font(size, "Bold")), 1000)
            self.assertNotIn(ln[0], "。，；、）")                                    # 標點不在行首

    def test_rain_probability_labelled_with_period(self):
        self.assertEqual(morning.label_overview_pop("降雨機率20%。", "2026-12-23T06:00:00+08:00", "2026-12-23T18:00:00+08:00"), "白天降雨機率20%。")
        self.assertNotIn("降雨機率", morning.label_overview_pop("降雨機率20%。", "2026-12-23T06:00:00+08:00", None))     # 查無時段就拿掉，不猜
        self.assertEqual(insights.pop_peak([10, 70, 30]), (70, "今午"))
        src = open(morning.__file__, encoding="utf-8").read()
        self.assertIn("長條為各時段降雨機率（%，非雨量）", src)

    def test_bars_grouped_in_rendered_image(self):
        now = datetime(2026, 12, 23, 7, 0, tzinfo=TPE)
        mk = lambda n, p: {"name": n, "pops": p, "lo": 14, "hi": 19, "wx": ["多雲"], "rh": 70, "count": 1, "total": 1}
        regs = [mk("北", [100, 100, 100]), mk("竹", [60, 100, 30]), mk("中", [20, 10, 5]), mk("南", [0, 10, None]), mk("東", [80, 95, 100])]
        path = "/tmp/_bars_test.jpg"
        morning.render(path, now, regs, "", headline="測試結論。")
        from PIL import Image
        im = Image.open(path).convert("RGB")
        base = 1080 + morning.UP + morning.HEAD_GAP
        # 在底線上方 6px 掃第 1 區：藍色柱（#1747A6／#3B8FD0）應連成三段，段間距 ≤6px
        y = base - 6
        w = 1080 / 5
        x0, x1 = int(w / 2 - 90), int(w / 2 + 90)
        def barpx(px): return px[2] > 150 and px[0] < 90
        runs, cur = [], None
        for x in range(x0, x1):
            on = barpx(im.getpixel((x, y)))
            if on and cur is None: cur = x
            if not on and cur is not None: runs.append((cur, x - 1)); cur = None
        if cur is not None: runs.append((cur, x1 - 1))
        self.assertEqual(len(runs), 3, runs)
        for (a, b), (c, d_) in zip(runs, runs[1:]):
            self.assertLessEqual(c - b - 1, 6)
        self.assertLessEqual(runs[-1][1] - runs[0][0] + 1, 2 * morning.GROUP_HALF)


class ColdWording(unittest.TestCase):
    def test_official_ranges(self):
        w = insights.cold_wording
        for lo, want in [(10, "預報達寒流"), (11, "預報達強烈大陸冷氣團"), (12, "預報達強烈大陸冷氣團"),
                         (13, "預報達大陸冷氣團"), (14, "預報達大陸冷氣團"), (15, None), (None, None)]:
            self.assertEqual(w(lo), want, lo)


class TaipeiLowDate(unittest.TestCase):
    def test_overnight_low_belongs_to_next_morning(self):
        rows = [{"t": "2026-12-25T06:00:00+08:00", "end": "2026-12-25T18:00:00+08:00", "MinTemperature": "14"},
                {"t": "2026-12-25T18:00:00+08:00", "end": "2026-12-26T06:00:00+08:00", "MinTemperature": "10"},
                {"t": "2026-12-26T06:00:00+08:00", "end": "2026-12-26T18:00:00+08:00", "MinTemperature": "11"}]
        self.assertEqual(insights.taipei_lows({"最低溫度": rows}), {"2026-12-25": 14, "2026-12-26": 10})


if __name__ == "__main__":
    unittest.main()
