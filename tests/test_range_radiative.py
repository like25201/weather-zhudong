"""任務 20261227-01：五區最低到最高（三處同值）、輻射冷卻句、寒流概況力道。資料皆為假資料。"""
import contextlib, io, os, sys, tempfile, unittest
from datetime import datetime, timedelta
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import evening, fetch, insights, morning, synoptic

DAY = "2026-12-28"
at = lambda h, m=0, d=27: datetime(2026, 12, d, h, m, tzinfo=fetch.TPE)
# 竹苗三縣市低溫不同：平均 (8+11+11)/3＝10，區內最低＝8
TEMPS = {"新竹市": (11, 13), "新竹縣": (8, 12), "苗栗縣": (11, 14)}


def records(day=DAY):
    def el(name, key, vals):
        return {"ElementName": name, "Time": [{"StartTime": f"{day}T{h:02d}:00:00+08:00", "ElementValue": [{key: str(v)}]}
                                              for h, v in vals]}
    locs = []
    for _, cs in morning.REGIONS:
        for c in cs:
            lo, hi = TEMPS.get(c, (15, 19))
            locs.append({"LocationName": c, "WeatherElement": [
                el("溫度", "Temperature", [(6, lo), (12, hi), (18, lo + 1)]),
                el("3小時降雨機率", "ProbabilityOfPrecipitation", [(6, 10), (12, 10), (18, 10)]),
                el("天氣現象", "Weather", [(6, "晴"), (12, "晴"), (18, "晴")]),
                el("相對濕度", "RelativeHumidity", [(6, 70)])]})
    return {"Locations": [{"Location": locs}]}


def region(regs, name="竹、苗"):
    return next(r for r in regs if r["name"] == name)


class Range(unittest.TestCase):
    def setUp(self):
        self.data = morning.counties(records())
        self.regs = morning.regions({c: morning.county_summary(self.data[c], DAY) for _, cs in morning.REGIONS for c in cs})

    def test_min_and_max_not_average(self):
        r = region(self.regs)
        self.assertEqual((r["lo"], r["hi"]), (8, 14))

    def test_word_keeps_low_end(self):
        # 低高差 6–16° 不能寫「溫差稍大」把低溫蓋掉
        for lo in (8, 13, 14):
            r = {"name": "竹、苗", "lo": lo, "hi": 22, "pops": [10], "wx": ["晴"], "rh": 70}
            self.assertNotEqual(morning.phrase(r), "溫差稍大", lo)
        self.assertEqual(morning.phrase(region(self.regs)), "夜晨寒冷")

    def test_morning_evening_card_and_site_same_values(self):
        card = {}
        text = "\n".join(evening.region_lines("k", DAY, lambda *a: records(), card))
        site = morning.outlook_region_days(self.data, at(6, d=28))
        dist = morning.distribution_periods(self.data, DAY)
        for r in self.regs:
            want = f"{r['lo']}–{r['hi']}°"
            self.assertEqual(next(x for x in card["regions"] if x["name"] == r["name"])["temp"], want)
            self.assertIn(f"{r['name']}：{want}", text)
            day = dict(site)[r["name"]][0]
            self.assertEqual((day["lo"], day["hi"]), (r["lo"], r["hi"]))
        noon = region(dict(dist)["中午"])
        self.assertEqual((noon["temp"], noon["hi"]), (12, 14))

    def test_span_log_names_source_county(self):
        line = morning.span_log({c: morning.county_summary(self.data[c], DAY) for c in TEMPS})[1]
        self.assertTrue(line.startswith("竹、苗：最低 8（新竹縣）、最高 14（苗栗縣）；各縣市 新竹市 11/13"), line)

    def test_missing_is_none(self):
        self.assertEqual(morning.span([None], []), (None, None))


def hourly(day=DAY, wind=1, dew=6, sky="晴"):
    hours = range(0, 9)
    return {"ok": True, "data": {
        "溫度": [{"t": f"{day}T{h:02d}:00:00+08:00", "Temperature": str(6 + h % 3)} for h in hours],
        "風速": [{"t": f"{day}T{h:02d}:00:00+08:00", "WindSpeed": str(wind)} for h in (0, 3, 6)],
        "露點溫度": [{"t": f"{day}T{h:02d}:00:00+08:00", "DewPoint": str(dew)} for h in hours],
        "天氣現象": [{"t": f"{day}T{h:02d}:00:00+08:00", "end": f"{day}T{h + 3:02d}:00:00+08:00", "Weather": sky}
                  for h in (0, 3, 6)]}}


class Radiative(unittest.TestCase):
    def say(self, sec):
        return insights.radiative_cooling(sec, DAY, at(19))

    def test_all_three_with_evidence(self):
        self.assertEqual(self.say(hourly()), "明天清晨竹東 6° 有輻射冷卻：天晴、風弱（1 m/s 內）、空氣乾（露點 6° 內）")

    def test_any_condition_missing_is_silent(self):
        for kw in ({"wind": 3}, {"dew": 11}, {"sky": "多雲時晴"}, {"sky": "陰"}, {"wind": ">= 11"}, {"dew": None}):
            self.assertIsNone(self.say(hourly(**kw)), kw)

    def test_log_shows_which_condition_failed(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.say(hourly(wind=3))
        self.assertIn("風速最高 3 m/s（不符）", out.getvalue())
        self.assertIn("露點最高 6°（符合）", out.getvalue())

    def test_bad_or_partial_data_is_silent(self):
        for name in ("溫度", "風速", "露點溫度", "天氣現象"):
            sec = hourly()
            del sec["data"][name]
            self.assertIsNone(self.say(sec), name)
            sec = hourly()
            sec["data"][name] = sec["data"][name][:1]          # 只有清晨前段
            self.assertIsNone(self.say(sec), name)
        self.assertIsNone(self.say({**hourly(), "stale": True}))
        self.assertIsNone(self.say({**hourly(), "ok": False}))
        self.assertIsNone(self.say(None))
        self.assertIsNone(insights.radiative_cooling(hourly(), "2026-12-29", at(19)))


class ColdWave(unittest.TestCase):
    now = at(5, 40)

    def stations(self):
        return [{"lat": 25.0, "lon": 121.5, "wdir": 45, "wind": 5, "gust": 10, "name": "x", "pres": 1028}
                for _ in range(20)]

    def forecast(self):
        return {"3小時降雨機率": [{"t": "2026-12-27T06:00:00+08:00", "ProbabilityOfPrecipitation": "10"}],
                "相對濕度": [{"t": "2026-12-27T06:00:00+08:00", "RelativeHumidity": "65"}],
                "溫度": [{"t": f"2026-12-27T{h:02d}:00:00+08:00", "Temperature": str(t)} for h, t in ((6, 6), (12, 12))],
                "天氣現象": [{"t": "2026-12-27T06:00:00+08:00", "Weather": "晴"}]}

    def judge(self, **kw):
        return synoptic.judge(self.stations(), self.forecast(), "", self.now, obs_time=self.now, **kw)

    def test_words_first_numbers_second(self):
        lines = self.judge(cold_wave=True)
        self.assertEqual(lines[0], "寒流影響：偏北風持續送冷空氣、空氣偏乾、清晨最冷")
        self.assertFalse(any(c.isdigit() for c in lines[0]))
        self.assertEqual(lines[1], "依據：氣壓 1028 hPa、20 站偏北風")

    def test_dry_only_with_humidity_evidence(self):
        fc = self.forecast()
        del fc["相對濕度"]
        lines = synoptic.judge(self.stations(), fc, "", self.now, obs_time=self.now, cold_wave=True)
        self.assertNotIn("空氣偏乾", lines[0])

    def test_not_cold_wave_unchanged_and_no_data_no_claim(self):
        self.assertTrue(any(s.startswith("乾冷轉晴") for s in self.judge()))
        self.assertEqual(synoptic.judge([], {}, "", self.now, cold_wave=True), [])


class Outputs(unittest.TestCase):
    def test_morning_and_evening_carry_the_sentence(self):
        with tempfile.TemporaryDirectory() as t:
            out, st = os.path.join(t, "data"), os.path.join(t, "m")
            os.makedirs(out)
            fc = {"hourly": {**hourly(), "fetched": at(5, 30).isoformat()}}
            morning.dump(os.path.join(out, "forecast.json"), fc)
            seen = {}

            def draw(path, *a, **kw):
                seen.update(kw)
                open(path, "wb").write(b"x")
            morning.build(out, st, at(6, 10), "auto", "k", get_records=lambda: records("2026-12-27"),
                          chart=lambda *a: None, draw=draw)
            self.assertIn("輻射冷卻", seen["radiative"])
            card = {}
            text = evening.compose(fc, at(19), "k", lambda *a: records(), None, card)[0]
            self.assertIn(card["radiative"] + "\n", text)
            self.assertEqual(card["radiative"], seen["radiative"])


if __name__ == "__main__":
    unittest.main()
