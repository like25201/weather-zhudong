"""任務 20261229-01 早報校準包二：邊界案例。資料皆為假資料。"""
import os, sys, unittest
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import cooldown, evening, feel, fetch, insights, morning

NOW = datetime(2026, 12, 29, 5, 40, tzinfo=fetch.TPE)
DAY = "2026-12-29"


def rows(key, values):
    return [{"t": f"{DAY}T{h:02d}:00:00+08:00", key: str(v)} for h, v in values]


def felt_doc(value, hour=6):
    return {"fetched": NOW.isoformat(),
            "data": [{"t": f"{DAY}T{h:02d}:00", "at": value if h == hour else value + 3} for h in range(24)]}


def home(value, temps=((6, 15), (12, 20), (18, 17))):
    fc = {"hourly": {"ok": True, "data": {"溫度": rows("Temperature", temps)}}}
    return feel.today_line(fc, felt_doc(value), NOW, None)


class Felt(unittest.TestCase):
    def test_not_below_day_low_is_omitted(self):
        for value in (15, 16):
            self.assertEqual(home(value), "竹東今天 15–20°")

    def test_less_than_two_below_same_hour_is_omitted(self):
        self.assertEqual(home(14), "竹東今天 15–20°")

    def test_two_below_is_shown(self):
        self.assertEqual(home(13), "竹東今天 15–20°，清晨體感約 13°（模式估算）")

    def test_cold_feel_shown_even_if_close(self):
        self.assertIn("體感約 9°", home(9, ((6, 10), (12, 16), (18, 14))))


class Warning_(unittest.TestCase):
    def warn(self, lo):
        d = lambda date, lo: {"date": date, "lo": lo, "hi": 20, "pop": 10}
        return insights.early_warning([d("2026-12-30", 18), d("2026-12-31", lo)])

    def test_low_threshold_13(self):
        self.assertIsNone(self.warn(14))
        self.assertIsNone(self.warn(15))
        self.assertIn("低溫約 13°", self.warn(13)["text"])


class WetCold(unittest.TestCase):
    def word(self, pop, name="北、桃"):
        return morning.phrase({"name": name, "lo": 13, "hi": 16, "pops": [pop, 0, 0], "wx": ["陰"], "rh": 95})

    def test_low_pop_never_wet_cold(self):
        for name, _ in morning.REGIONS:
            for pop in (0, 10, 20):
                self.assertNotEqual(self.word(pop, name), "濕冷", (name, pop))

    def test_levels_by_pop_not_humidity(self):   # 任務 20270102-02：三級只看降雨，濕度不算
        self.assertEqual([self.word(p) for p in (30, 40, 60)], ["乾冷", "寒冷", "濕冷"])


class Pops(unittest.TestCase):
    def test_region_pop_is_county_max_and_temps_unchanged(self):
        r = next(r for r in morning.regions({"臺北市": (17, 21, [30, None, 10], ["陰"], 80),
                                             "新北市": (16, 21, [90, None, 20], ["陰"], 90)}) if r["name"] == "北、桃")
        self.assertEqual((r["lo"], r["hi"], r["pops"], r["rh"]), (16, 21, [90, None, 20], 85))

    def test_six_regions(self):
        self.assertEqual([n for n, _ in morning.REGIONS], ["北、桃", "竹、苗", "中～嘉", "南高屏", "基、宜", "花、東"])


class Overview(unittest.TestCase):
    def hourly(self, pop=70, rh=94):
        hours = (6, 9, 12, 15, 18, 21)
        return {"ok": True, "data": {"溫度": rows("Temperature", [(6, 15), (12, 20)]),
                                     "3小時降雨機率": rows("ProbabilityOfPrecipitation", [(h, pop) for h in hours]),
                                     "相對濕度": rows("RelativeHumidity", [(h, rh) for h in hours])}}

    def test_warmer_wet_cold(self):
        self.assertEqual(morning.overview_lines(self.hourly(), DAY, [11, 21], [15, 21]),
                         ["竹東氣溫回升，但水氣多，全天濕冷", "依據：低溫較昨升4°、雨70%、濕度94%"])

    def test_temperature_words(self):
        for prev, today, word in (([15, 25], [15, 20], "氣溫下降"), ([15, 20], [16, 21], "氣溫變化小"),
                                  ([11, 24], [15, 20], "清晨回溫、白天轉涼"), ([15, 20], [11, 24], "日夜溫差變大")):
            self.assertEqual(morning.temp_trend(prev, today)[0], word)
        self.assertEqual(morning.temp_trend([None, 20], [15, 20]), (None, None))

    def test_no_surface_system_words(self):
        text = "".join(morning.overview_lines(self.hourly(), DAY, [18, 25], [15, 20]))
        for word in ("高壓", "低壓", "鋒面", "冷氣團"):
            self.assertNotIn(word, text)

    def test_low_pop_no_wet_cold(self):
        self.assertNotIn("濕冷", "".join(morning.overview_lines(self.hourly(10), DAY, [11, 21], [15, 21])))

    def test_without_yesterday_no_trend(self):
        self.assertEqual(morning.overview_lines(self.hourly(), DAY, None, [15, 21])[0], "竹東水氣多，全天濕冷")

    def test_not_enough_facts(self):
        self.assertEqual(morning.overview_lines({"ok": True, "data": {}}, DAY, [11, 21], [15, 21]), [])
        self.assertEqual(morning.overview_lines(None, DAY, [11, 21], [15, 21]), [])

    def test_previous_temps(self):
        state = {"date": "2026-12-28", "regs_date": "2026-12-28", "regs": [{"name": "竹、苗", "lo": 11, "hi": 21}]}
        self.assertEqual(morning.previous_temps(state, NOW), [11, 21])
        self.assertEqual(morning.previous_temps({"date": DAY, "prev_temps": [11, 21]}, NOW), [11, 21])
        self.assertIsNone(morning.previous_temps({**state, "regs_date": "2026-12-27"}, NOW))



class RainTitle(unittest.TestCase):
    def title(self, mm, pops=(70, 70, 70)):
        summary = f"今日累積雨量最大約 {mm}mm（主要降雨區：北部）・雨勢：少"
        return [t for t, _ in morning.rain_title([{"name": "竹、苗", "pops": list(pops)}], summary)]

    def test_region_and_max_mm(self):
        self.assertEqual(self.title(30), ["主要降雨區：北部・最大約30mm"])

    def test_light_but_long(self):
        self.assertEqual(self.title(10)[1], "雨量不大、但下得久（竹苗）")
        self.assertEqual(len(self.title(15)), 1)
        self.assertEqual(len(self.title(10, (70, 20, 70))), 1)

    def test_no_estimate_no_title(self):
        self.assertEqual(morning.rain_title([], None), [])

class EveningFelt(unittest.TestCase):
    """08:29 裁決第 3 點：晚報套同一條體感省略規則。"""
    def text(self, value, temps=((0, 16), (6, 15), (12, 20), (18, 17)), hour=6):
        def no_net(*a):
            raise RuntimeError("測試不連網")
        fc = {"hourly": {"ok": True, "data": {"溫度": rows("Temperature", temps)}}}
        card = {}
        out = evening.compose(fc, datetime(2026, 12, 28, 19, 5, tzinfo=fetch.TPE), "", no_net,
                              felt_doc(value, hour), card)[0]
        return out, card

    def test_not_below_day_low_is_omitted(self):
        for value in (15, 16):
            out, card = self.text(value)
            self.assertNotIn("體感", out)
            self.assertIsNone(card["felt"])

    def test_close_to_same_hour_is_omitted(self):
        self.assertNotIn("體感", self.text(14)[0])

    def test_two_below_is_shown(self):
        self.assertIn("清晨體感約 13°", self.text(13)[0])

    def test_cold_feel_shown_even_if_close(self):
        self.assertIn("體感約 9°", self.text(9, ((0, 11), (6, 10), (12, 16), (18, 14)))[0])


class NoUmbrella(unittest.TestCase):
    """08:29 裁決第 2 點：只講降雨事實，不寫帶傘。"""
    def test_headline(self):
        r = {"name": "竹、苗", "lo": 17, "hi": 20, "pops": [70, 60, 50], "wx": ["短暫雨"], "rh": 94}
        line = insights.headline([r])
        self.assertIn("降雨機率最高 70%", line)
        for word in ("傘", "雨具"):
            self.assertNotIn(word, line)

    def test_cooldown_tips(self):
        res = {"rows": [{"name": "竹、苗", "mh": 20, "ml": 15, "pop": 60}], "rain": ["竹、苗"]}
        text = "".join(cooldown.tips(res))
        self.assertIn("竹苗降雨機率最高 60%。", text)
        for word in ("傘", "雨具"):
            self.assertNotIn(word, text)

    def test_no_umbrella_left_in_push_sources(self):
        base = os.path.join(os.path.dirname(__file__), "..", "scripts")
        for name in ("morning.py", "insights.py", "cooldown.py", "evening.py"):
            with open(os.path.join(base, name), encoding="utf-8") as f:
                text = f.read()
            for phrase in ("記得帶傘", "出門帶", "有雨帶傘"):
                self.assertNotIn(phrase, text, name)


if __name__ == "__main__":
    unittest.main()
