"""2026-12-19 早報口徑不一致的回歸測試：
概況 20%（白天）vs 結論行 100%（晚上）要標時段；結論行降幅 7° vs 預警 9° 要同一個數字。"""
import os, re, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import insights
import morning

DAYS = [  # 竹東鄉鎮日資料：12/19 高 28 → 12/20 高 19（降 9）
    {"date": "2026-12-19", "lo": 17, "hi": 28, "pop": 20, "rh": 80, "wx": ["多雲"]},
    {"date": "2026-12-20", "lo": 12, "hi": 19, "pop": 80, "rh": 90, "wx": ["雨"]},
    {"date": "2026-12-21", "lo": 12, "hi": 19, "pop": 30, "rh": 80, "wx": ["陰"]},
]
# 縣市區域值今日高 26、明日高 19（舊版結論行就是拿這組算出 7°）
REGS = [{"name": "竹、苗", "lo": 17, "hi": 26, "pops": [10, 20, 100], "wx": ["多雲"], "rh": 80}]
TOMORROW = [{"name": "竹、苗", "lo": 12, "hi": 19, "pops": [], "wx": []}]
DATA = {"新竹縣": {"天氣預報綜合描述": [
    {"t": "2026-12-19T06:00:00+08:00", "end": "2026-12-19T18:00:00+08:00",
     "WeatherDescription": "多雲。降雨機率20%。稍有寒意至舒適。東北風 平均風速1-2級。"}]}}


class Pop1219(unittest.TestCase):
    def test_overview_pop_has_period(self):
        text = morning.county_overview(DATA, "2026-12-19")
        self.assertIn("白天降雨機率20%", text)
        self.assertIsNone(re.search(r"(?<!白天)(?<!晚上至清晨)降雨機率", text))

    def test_overview_pop_dropped_without_period(self):
        for end in (None, "", "壞掉"):
            d = {"新竹縣": {"天氣預報綜合描述": [{**DATA["新竹縣"]["天氣預報綜合描述"][0], "end": end}]}}
            text = morning.county_overview(d, "2026-12-19")
            self.assertNotIn("降雨機率", text)
            self.assertIn("多雲", text)

    def test_other_periods(self):
        self.assertEqual(morning.period_label("2026-12-19T18:00:00+08:00", "2026-12-20T06:00:00+08:00"), "晚上至清晨")
        self.assertEqual(morning.period_label("2026-12-19T06:00:00+08:00", "2026-12-19T12:00:00+08:00"), "06–12時")

    def test_headline_peak_has_slot(self):
        text = insights.headline(REGS, TOMORROW, days=DAYS, today_iso="2026-12-19")
        self.assertIn("今晚竹苗降雨機率最高 100%", text)

    def test_whole_day_value_not_labelled_as_morning(self):
        # forecast.json 用的 regs 只有整日最大值一個元素：標「今日」，不可標成「今早」
        regs = [{"name": "竹、苗", "lo": 17, "hi": 26, "pops": [100], "wx": [], "rh": 80}]
        text = insights.headline(regs, scope="竹東")
        self.assertIn("今日竹東降雨機率最高 100%", text)
        self.assertNotIn("今早", text)

    def test_outlook_reason_uses_same_drop(self):
        ok, reasons = insights.outlook_trigger(DAYS)
        self.assertIn("12-20 高溫降約 9°", reasons)

    def test_peak_tie_lists_all_slots(self):
        self.assertEqual(insights.pop_peak([None, 60, 60]), (60, "今午／今晚"))
        self.assertIsNone(insights.pop_peak([None, None, None]))


class Drop1219(unittest.TestCase):
    def drops(self, days):
        head = insights.headline(REGS, TOMORROW, days=days, today_iso="2026-12-19")
        warn = insights.early_warning(days)
        h = re.search(r"高溫降約 (\d+)°", head)
        w = re.search(r"高溫降約 (\d+)°", warn["items"][0]["text"]) if warn else None
        return head, warn, h and int(h.group(1)), w and int(w.group(1))

    def test_same_number_in_headline_and_warning(self):
        head, warn, h, w = self.drops(DAYS)
        self.assertEqual((h, w), (9, 9))                       # 不再是 7 vs 9
        self.assertEqual(warn["items"][0]["date"], "2026-12-20")

    def test_missing_data_shows_no_drop_anywhere(self):
        days = [DAYS[0], {**DAYS[1], "hi": None}, DAYS[2]]
        head, warn, h, w = self.drops(days)
        self.assertIsNone(h)
        self.assertNotIn("高溫降", head)
        self.assertTrue(warn is None or "高溫降" not in warn["items"][0]["text"])
        # 沒有竹東日資料：結論行也不拿區域值湊降幅
        self.assertNotIn("高溫降", insights.headline(REGS, TOMORROW, days=None))

    def test_gap_days_not_compared(self):
        self.assertIsNone(insights.high_drop(DAYS[0], {**DAYS[2], "date": "2026-12-22"}))


@unittest.skipUnless(morning.HAS_PIL if hasattr(morning, "HAS_PIL") else True, "缺 Pillow")
class Render1219(unittest.TestCase):
    def test_real_render_no_overflow(self):
        try:
            morning.font(20, "Bold"); morning.font(20, "Regular")
        except Exception:
            self.skipTest("缺字型")
        import tempfile
        from datetime import datetime
        import fetch
        from PIL import Image, ImageDraw
        overview = morning.county_overview(DATA, "2026-12-19")
        head = insights.headline(REGS, TOMORROW, overview, days=DAYS, today_iso="2026-12-19") + \
            "今日累積雨量最大約 40mm（主要降雨區：東北部）・雨勢：多"
        d = ImageDraw.Draw(Image.new("RGB", (1080, 10)))
        size, lines = morning.fit_headline(d, head)
        self.assertEqual("".join(lines), head)
        self.assertGreaterEqual(size, 22)
        for ln in lines:
            self.assertLessEqual(d.textlength(ln, font=morning.font(size, "Bold")), 1000)
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "m.jpg")
            now = datetime(2026, 12, 19, 6, 0, tzinfo=fetch.TPE)
            regs = [{**REGS[0], "name": n} for n in ("北、桃", "竹、苗", "中～屏", "基、宜", "花、東")]
            morning.render(p, now, regs, "測試", overview=overview, headline=head)
            self.assertGreater(os.path.getsize(p), 10000)


if __name__ == "__main__":
    unittest.main()
