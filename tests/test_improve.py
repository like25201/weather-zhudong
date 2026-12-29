"""改進包測試：標籤起算、判讀用詞、提前預警、告警節流、分布/展望圖守衛。"""
import os, sys, tempfile, unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import composite, health_alert, insights

TPE = timezone(timedelta(hours=8))


class TestForecastBase(unittest.TestCase):
    """實測證據案例（圖內有效起點）：發布時刻不同，型態不同。"""
    CASES = [
        ("2026-12-11T16:48:00+08:00", "12h", "2026-12-11 20:00"),
        ("2026-12-11T16:48:00+08:00", "6h", "2026-12-11 20:00"),
        ("2026-12-12T04:58:00+08:00", "12h", "2026-12-12 08:00"),
        ("2026-12-12T04:59:00+08:00", "6h", "2026-12-12 08:00"),
        ("2026-12-13T04:21:00+08:00", "12h", "2026-12-13 08:00"),
        # 中午：12h 仍是早上那報（08:00），6h 已換新報（14:00）——共用起點必錯一組
        ("2026-12-13T11:15:00+08:00", "12h", "2026-12-13 08:00"),
        ("2026-12-13T11:15:00+08:00", "6h", "2026-12-13 14:00"),
        ("2026-12-14T04:56:00+08:00", "12h", "2026-12-14 08:00"),
        ("2026-12-14T17:25:30+08:00", "12h", "2026-12-14 20:00"),
        ("2026-12-14T17:26:54+08:00", "6h", "2026-12-14 20:00"),
        # 深夜報：發布 23:30，有效起點隔日 02:00
        ("2026-12-14T23:10:00+08:00", "6h", "2026-12-15 02:00"),
    ]

    def test_evidence_cases(self):
        for issued, group, expect in self.CASES:
            base = composite.forecast_base(issued, group)
            self.assertEqual(base.strftime("%Y-%m-%d %H:%M"), expect, f"{issued} {group}")

    def test_bad_input(self):
        self.assertIsNone(composite.forecast_base(None, "6h"))
        self.assertIsNone(composite.forecast_base("不是時間", "12h"))


class TestComfort(unittest.TestCase):
    def test_wet_cool_not_comfortable(self):
        # 2026-12-14 竹苗實況：18-21°、降雨機率 40%、濕度 90% → 濕涼，不是涼爽舒適
        self.assertEqual(insights.comfort_phrase(21, 18, pop=40, rh=90, wx="短暫陣雨"), "濕涼")

    def test_dry_cool(self):
        self.assertEqual(insights.comfort_phrase(21, 16, pop=10, rh=60, wx="晴"), "稍涼")  # 修正包6：清晨16°寫稍涼

    def test_wet_cold(self):
        self.assertEqual(insights.comfort_phrase(19, 17, pop=70, rh=95), "濕冷")

    def test_headline(self):
        regs = [{"name": "竹、苗", "lo": 18, "hi": 21, "pops": [40, 20, 20], "wx": ["短暫陣雨"], "rh": 90}]
        tomorrow = [{"name": "竹、苗", "lo": 15, "hi": 17, "pops": [60], "wx": ["雨"]}]
        days = [{"date": "2026-12-14", "hi": 21}, {"date": "2026-12-15", "hi": 17}]
        text = insights.headline(regs, tomorrow, "鋒面通過，東北季風增強", days=days, today_iso="2026-12-14")
        self.assertIn("鋒面", text)
        self.assertIn("濕涼", text)
        self.assertIn("轉涼", text)


class TestOutlookWarning(unittest.TestCase):
    DAYS = [
        {"date": "2026-12-17", "lo": 16, "hi": 25, "pop": 20, "rh": 70, "wx": ["多雲"]},
        {"date": "2026-12-18", "lo": 16, "hi": 24, "pop": 40, "rh": 80, "wx": ["短暫雨"]},
        {"date": "2026-12-19", "lo": 13, "hi": 19, "pop": 80, "rh": 90, "wx": ["雨"]},
        {"date": "2026-12-20", "lo": 13, "hi": 18, "pop": 70, "rh": 90, "wx": ["雨"]},
    ]

    def test_trigger(self):
        ok, reasons = insights.outlook_trigger(self.DAYS)
        self.assertTrue(ok)
        self.assertTrue(reasons)

    def test_no_trigger_calm(self):
        calm = [{"date": f"2026-12-{d}", "lo": 18, "hi": 26, "pop": 10, "rh": 60, "wx": ["晴"]}
                for d in (17, 18, 19)]
        self.assertFalse(insights.outlook_trigger(calm)[0])
        self.assertIsNone(insights.early_warning(calm))

    def test_early_warning(self):
        warn = insights.early_warning(self.DAYS)
        self.assertIsNotNone(warn)
        self.assertIn("12/19", warn["text"])
        self.assertIn("13°", warn["text"])

    def test_daily_series(self):
        weekly = {"最低溫度": [{"t": "2026-12-19T06:00:00+08:00", "MinTemperature": "14"}],
                  "最高溫度": [{"t": "2026-12-19T06:00:00+08:00", "MaxTemperature": "19"}],
                  "12小時降雨機率": [{"t": "2026-12-19T06:00:00+08:00", "ProbabilityOfPrecipitation": "80"}],
                  "平均相對濕度": [], "天氣現象": [{"t": "2026-12-19T06:00:00+08:00", "Weather": "雨"}]}
        days = insights.daily_series(weekly)
        self.assertEqual(days[0]["lo"], 14)
        self.assertEqual(days[0]["pop"], 80)


class TestHealthAlert(unittest.TestCase):
    def test_throttle_and_reset(self):
        now = datetime(2026, 12, 14, 6, 0, tzinfo=TPE)
        alert, state = health_alert.decide({}, now, ok=False)
        self.assertTrue(alert)
        alert, state = health_alert.decide(state, now + timedelta(minutes=30), ok=False)
        self.assertFalse(alert)  # 同一波故障 2 小時內不重複吵
        alert, state = health_alert.decide(state, now + timedelta(hours=3), ok=False)
        self.assertTrue(alert)
        _, state = health_alert.decide(state, now + timedelta(hours=4), ok=True)
        alert, _ = health_alert.decide(state, now + timedelta(hours=4, minutes=10), ok=False)
        self.assertTrue(alert)  # 恢復後再失敗，重新告警


class TestRenderGuards(unittest.TestCase):
    def test_bad_data_returns_false(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertFalse(insights.render_distribution(os.path.join(td, "x.jpg"), [], ""))
            self.assertFalse(insights.render_outlook(os.path.join(td, "y.jpg"), [], ""))

    def test_render_if_fonts_available(self):
        try:
            insights._font(20)
        except Exception:
            self.skipTest("缺 Noto Sans CJK 字型，畫圖測試跳過")
        periods = [("清晨", [{"name": n, "temp": 18, "wx": "陰"} for n in
                              ("北、桃", "竹、苗", "中～嘉", "南高屏", "基、宜", "花、東")])]
        region_days = [("竹、苗", [{"date": "2026-12-19", "lo": 14, "hi": 19, "pop": 80}])]
        with tempfile.TemporaryDirectory() as td:
            self.assertTrue(insights.render_distribution(os.path.join(td, "d.jpg"), periods, "12/14 05:42 產圖"))
            self.assertTrue(insights.render_outlook(os.path.join(td, "o.jpg"), region_days, "12/14 05:42 產圖", ["低溫下探 14°"]))


if __name__ == "__main__":
    unittest.main()
