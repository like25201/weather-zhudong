"""任務 20261230-01 天氣站全面審查修正包：邊界案例。資料皆為假資料。"""
import os, sys, tempfile, unittest
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import fetch, insights, morning, verdict, warning_charts as wc

TODAY = date(2026, 12, 30)


def period(start, end, key="MinTemperature", value=13):
    iso = lambda s: f"2026-{s}:00+08:00" if s else None
    return {"t": iso(start), "end": iso(end), key: str(value)}


class LowDate(unittest.TestCase):
    def test_boundaries(self):
        for start, end, want in [("12-31T18:00", "12-31T23:59", "2026-12-31"),
                                 ("12-31T12:00", "12-31T18:00", "2026-12-31"),
                                 ("12-31T18:00", None, "2026-12-31"),            # 沒有結束時間：開始日
                                 ("12-31T12:00", "12-31T00:00", "2026-12-31"),    # 結束在 00:00：開始日
                                 ("12-31T00:00", "12-31T06:00", "2026-12-31"),
                                 ("12-31T06:00", "12-31T18:00", "2026-12-31")]:
            self.assertEqual(insights.low_date(period(start, end)), want, (start, end))

    def test_overnight_low_is_next_morning_for_zhudong_and_taipei(self):
        # 卡上實證：13° 在 12/31 18 時→1/1 6 時段，屬 1/1 清晨
        row = {"t": "2026-12-31T18:00:00+08:00", "end": "2027-01-01T06:00:00+08:00", "MinTemperature": "13"}
        weekly = {"最低溫度": [period("12-31T06:00", "12-31T18:00", value=16), row]}
        by = {d["date"]: d["lo"] for d in insights.daily_series(weekly)}
        self.assertEqual(by, {"2026-12-31": 16, "2027-01-01": 13})
        self.assertEqual(insights.taipei_lows(weekly), by)

    def test_warning_chart_cell_uses_same_date(self):
        el = {"最低溫度": [period("12-30T18:00", "12-31T06:00", value=11), period("12-31T06:00", "12-31T18:00", value=16),
                           period("12-31T18:00", "12-31T23:00", value=15)],
              "最高溫度": [period("12-31T06:00", "12-31T18:00", "MaxTemperature", 22)],
              "天氣現象": [period("12-31T06:00", "12-31T18:00", "Weather", "陰")]}
        self.assertEqual(wc.county_day(el, "2026-12-31")[:2], (11, 22))


class WeekCard(unittest.TestCase):
    def county(self, lo, hi):
        el = {"最低溫度": [], "最高溫度": [], "天氣現象": []}
        for i in range(7):
            t = f"{TODAY + timedelta(days=i)}T06:00:00+08:00"
            el["最低溫度"].append({"t": t, "MinTemperature": str(lo)})
            el["最高溫度"].append({"t": t, "MaxTemperature": str(hi)})
            el["天氣現象"].append({"t": t, "Weather": "陰"})
        return el

    def test_six_regions_same_as_everywhere_without_offshore(self):
        self.assertIs(morning.REGIONS, wc.REGIONS)
        self.assertEqual(len(wc.REGIONS), 6)
        counties = [c for _, cs in wc.REGIONS for c in cs]
        self.assertFalse({"澎湖縣", "金門縣", "連江縣"} & set(counties))

    def test_cell_is_min_to_max_not_average(self):
        data = {"新竹市": self.county(14, 24), "新竹縣": self.county(10, 20)}
        days = [(TODAY + timedelta(days=i)).isoformat() for i in (4, 5)]     # 首頁雨區圖併欄兩天
        self.assertEqual(wc.region_cell(data, ["新竹市", "新竹縣"], days)[:2], (10, 24))


class Degrade(unittest.TestCase):
    def test_region_counts_counties_with_data(self):
        r = morning.regions({"臺北市": (17, 21, [30, 0, 0], ["陰"], 80), "新北市": (None, None, [None] * 3, [], None)})
        north = r[0]
        self.assertEqual((north["count"], north["total"]), (1, 3))
        self.assertEqual((r[-1]["hi"], r[-1]["count"]), (None, 0))

    def test_render_with_a_missing_region(self):
        try:
            wc._font(20)
            morning.font(20)
        except Exception:
            self.skipTest("缺 Pillow 或字型")
        regs = morning.regions({"新竹縣": (17, 21, [30, 0, 0], ["陰"], 80)})
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "m.jpg")
            morning.render(path, datetime(2026, 12, 30, 5, 40, tzinfo=fetch.TPE), regs, "測試")
            self.assertGreater(os.path.getsize(path), 10000)


class WeekCardMissing(unittest.TestCase):
    def data(self, *drop):
        el = WeekCard().county(14, 22)
        return {n: el for _, ns in wc.REGIONS for n in ns if n not in drop}

    def render(self, data):
        try:
            wc._font(20)
        except Exception:
            self.skipTest("缺 Pillow 或字型")
        home = [{"date": (TODAY + timedelta(days=i)).isoformat(), "lo": 10, "hi": 18} for i in range(7)]
        with tempfile.TemporaryDirectory() as d:
            return wc.render_cold(os.path.join(d, "w.jpg"), data, home, TODAY, "測試")

    def test_counts_only_counties_with_data(self):
        days = [(TODAY + timedelta(days=1)).isoformat()]
        cell, missing = wc.partial_cell(self.data("新北市"), ["臺北市", "新北市", "桃園市"], days)
        self.assertEqual((cell[:2], missing), ((14, 22), 1))
        self.assertEqual(wc.partial_cell({}, ["基隆市", "宜蘭縣"], days), (None, 2))

    def test_other_region_missing_still_renders(self):
        self.assertTrue(self.render(self.data("新北市")))
        self.assertTrue(self.render(self.data("花蓮縣", "臺東縣")))
        self.assertTrue(self.render(self.data("新竹市")))          # 竹苗只缺一縣市

    def test_home_region_or_all_missing_blocks(self):
        self.assertFalse(self.render(self.data("新竹市", "新竹縣", "苗栗縣")))
        self.assertFalse(self.render({}))


class Humidity(unittest.TestCase):
    def test_daytime_mean_not_day_max(self):
        rows = [{"t": f"2026-12-30T{h:02d}:00:00+08:00", "RelativeHumidity": str(v)}
                for h, v in ((3, 99), (6, 70), (12, 60), (15, 80), (18, 99))]
        self.assertEqual(morning.county_summary({"相對濕度": rows}, "2026-12-30")[4], 70)


class Headline(unittest.TestCase):
    def test_pop_names_the_slot(self):
        today = [{"name": "竹、苗", "lo": 18, "hi": 23, "pops": [70], "wx": []}]
        text = insights.headline(today, scope="竹東", slots=[("清晨", None), ("上午", 20), ("下午", 40), ("晚上", 70)])
        self.assertIn("竹東降雨機率晚上最高 70%", text)

    def test_missing_night_low_does_not_print_none(self):
        today = [{"name": "竹、苗", "lo": None, "hi": 23, "pops": [0], "wx": []}]
        text = insights.headline(today, scope="竹東")
        self.assertIn("高溫 23°", text)
        self.assertNotIn("None", text)


class Basis(unittest.TestCase):
    def test_sky_is_not_repeated_under_the_headline(self):
        v = verdict.judge({"pop_values": [10, 10, 10, 10], "lo": 18, "hi": 24, "wx": ["陰"], "alert": {"state": "none"}})
        self.assertIn("陰天為主", v["head"])
        self.assertEqual(v["basis"], "")


class SiteFacts(unittest.TestCase):
    def test_no_clothing_or_gear_words_in_site(self):
        src = open(os.path.join(os.path.dirname(__file__), "..", "site", "app.js"), encoding="utf-8").read()
        start = src.index("function advice(")
        block = src[start:src.index("/* ---------- 逐時", start)]
        for word in ("外套", "長袖", "短袖", "衣物", "分層穿", "防曬", "防風", "保暖"):
            self.assertNotIn(word, block)


if __name__ == "__main__":
    unittest.main()
