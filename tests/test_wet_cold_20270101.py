"""任務 20270101-01：濕冷判定、判讀力道、圖示一致、預警時點與週卡標題。"""
import json, os, sys, unittest
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import insights, morning, warning_charts

TPE = timezone(timedelta(hours=8))
NOW = datetime(2027, 1, 1, 5, 42, tzinfo=TPE)


def reg(name="竹、苗", lo=11, hi=14, pops=(20, 20, 20), wx=("陰",), rh=70, **kw):
    return {"name": name, "lo": lo, "hi": hi, "pops": list(pops), "wx": list(wx), "rh": rh, **kw}


def station(h6, county="新竹縣", km=5, age=12):
    return {"county": county, "km": km, "h6": h6, "time": (NOW - timedelta(minutes=age)).isoformat()}


def section(rows, **kw):
    return {"ok": True, "fetched": NOW.isoformat(), "data": rows, **kw}


class WetCold(unittest.TestCase):
    def test_observed_night_rain_is_wet_cold_and_no_sun(self):
        r = reg(night_rain=True, wx=("多雲",))
        self.assertEqual(morning.phrase(r), "濕冷")
        self.assertEqual(morning.kind(r), "cloud")

    def test_dry_clear_day_stays_dry(self):
        r = reg(lo=13, hi=21, pops=(0, 0, 0), wx=("晴",), rh=55, night_rain=False)
        self.assertEqual(morning.phrase(r), "乾冷")
        self.assertEqual(morning.kind(r), "sun")

    def test_cool_region_with_night_rain(self):
        r = reg("花、東", lo=16, hi=20, wx=("多雲",), night_rain=True)
        self.assertEqual(morning.phrase(r), "濕涼")
        self.assertNotIn("濕", morning.phrase(reg("花、東", lo=18, hi=24, night_rain=True, wx=("多雲",))))

    def test_cold_boundary(self):
        self.assertEqual(morning.phrase(reg(lo=14, hi=19, night_rain=True)), "濕冷")
        self.assertEqual(morning.phrase(reg(lo=15, hi=19, night_rain=True)), "濕涼")

    def test_proxy_only_without_observation(self):
        self.assertEqual(morning.phrase(reg(felt=10)), "寒冷")      # 20270102-02：代理不成立濕冷
        self.assertNotEqual(morning.phrase(reg(felt=11)), "濕冷")
        self.assertNotEqual(morning.phrase(reg(felt=10, rh=69)), "濕冷")
        self.assertNotEqual(morning.phrase(reg(felt=10, hi=17)), "濕冷")
        self.assertNotEqual(morning.phrase(reg(felt=10, wx=("晴",))), "濕冷")
        self.assertNotEqual(morning.phrase(reg(felt=10, night_rain=False)), "濕冷")


class NightRain(unittest.TestCase):
    def wet(self, rows, name="竹、苗", **kw):
        return morning.night_rain(section(rows, **kw), NOW).get(name, (None,))[0]

    def test_station_and_share_thresholds(self):
        far = lambda v: station(v, km=30)
        self.assertTrue(self.wet([far(0.5), far(0), far(0)]))
        self.assertFalse(self.wet([far(0.5), far(0), far(0), far(0)]))
        self.assertFalse(self.wet([far(0.4), far(0.4), far(0)]))

    def test_home_stations(self):
        others = [station(0, km=30)] * 10
        self.assertTrue(self.wet([station(0.5), station(0.5), station(0), station(0)] + others))
        self.assertFalse(self.wet([station(0.5), station(0.5)] + others))       # 周邊不足 3 站

    def test_stale_or_missing_is_unknown(self):
        self.assertIsNone(self.wet([station(1, age=200)]))
        self.assertIsNone(self.wet([station(1)], stale=True))
        self.assertEqual(morning.night_rain({}, NOW), {})
        self.assertEqual(morning.night_rain(section([station(1)], ok=False), NOW), {})


class Judgement(unittest.TestCase):
    def lines(self, temps, word="濕冷", rained=True, felt=7):
        rows = lambda key, values: [{"t": f"2027-01-01T{6 + 3 * i:02d}:00:00+08:00", key: str(v)} for i, v in enumerate(values)]
        hourly = {"ok": True, "data": {"溫度": rows("Temperature", temps),
                                       "3小時降雨機率": rows("ProbabilityOfPrecipitation", [20] * len(temps)),
                                       "相對濕度": rows("RelativeHumidity", [74] * len(temps))}}
        return morning.overview_lines(hourly, "2027-01-01", [15, 23], [11, 14], word=word, felt=felt, rained=rained)

    def test_all_day_cold_wording(self):
        out = self.lines([13, 13, 13, 11, 11, 11])
        self.assertEqual(out[0], "竹東氣溫下降，全天濕冷")
        self.assertEqual(out[1], "依據：高溫較昨降9°、氣溫11–13°、體感7°")
        self.assertEqual(out[2], "另：夜裡雨量站有雨、雨20%、濕度74%")
        self.assertEqual(self.lines([13, 13, 11], word="乾冷", rained=False)[0], "竹東氣溫下降，全天乾冷")

    def test_all_day_boundary(self):
        self.assertIn("全天", self.lines([15, 14, 12])[0])
        self.assertNotIn("全天", self.lines([16, 14, 12])[0])

    def test_lines_fit_panel(self):
        from PIL import Image, ImageDraw
        d = ImageDraw.Draw(Image.new("RGB", (10, 10)))
        try:
            morning.font(20)
        except OSError:
            self.skipTest("沒有字型")
        out = self.lines([13, 13, 11])
        self.assertEqual(morning.judgement_lines(d, out), ["・" + x for x in out])


def day(n, lo, hi=18):
    return {"date": (date(2027, 1, 1) + timedelta(days=n)).isoformat(), "lo": lo, "hi": hi, "pop": 10}


class Warning(unittest.TestCase):
    def test_ongoing_cold_not_repeated(self):
        days = [day(0, 11, 13), day(1, 11, 14), day(2, 11, 15), day(3, 11, 20)]
        tp = {d["date"]: 13 for d in days}
        self.assertIsNone(insights.early_warning(days, taipei=tp))

    def test_colder_or_upgrade_is_new(self):
        days = [day(0, 11), day(1, 10), day(2, 9)]
        got = insights.early_warning(days)["items"]
        self.assertEqual([x["date"] for x in got], ["2027-01-03"])
        tp = {days[0]["date"]: 13, days[1]["date"]: 12, days[2]["date"]: 12}
        got = insights.early_warning([day(0, 11), day(1, 11), day(2, 11)], taipei=tp)["items"]
        self.assertEqual([x["marks"] for x in got], [{"cold": 2}])

    def test_new_spell_after_warm_day(self):
        got = insights.early_warning([day(0, 11), day(1, 16), day(2, 12)])["items"]
        self.assertEqual([x["date"] for x in got], ["2027-01-03"])


class WeekTitle(unittest.TestCase):
    def title(self, days):
        return warning_charts.headline(days, date(2027, 1, 1))

    def test_already_cold_today(self):
        days = [day(0, 11, 13), day(1, 11, 14), day(2, 11, 15), day(3, 11, 20), day(4, 14, 18)]
        self.assertEqual(self.title(days), ("持續寒冷", "竹東低溫 11°（1/1–1/4）"))

    def test_colder_later(self):
        self.assertEqual(self.title([day(0, 13, 15), day(1, 13, 16), day(2, 9, 12)])[0], "持續寒冷，週日更冷")

    def test_not_cold_today_unchanged(self):
        self.assertEqual(self.title([day(0, 18, 25), day(1, 12, 15)])[0], "明天起轉冷")


if __name__ == "__main__":
    unittest.main()
