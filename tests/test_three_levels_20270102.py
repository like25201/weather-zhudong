"""任務 20270102-02：六區標籤與網站 headline 同一套三級（濕冷／寒冷／乾冷）。
數值取自 2027-01-01、01-02 早報排程 log；headline 的鄉鎮逐日值依當日實況設定。"""
import json, os, sys, tempfile, unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import fetch, insights, morning

TPE = timezone(timedelta(hours=8))
LEVELS = ("濕冷", "寒冷", "乾冷")


def reg(name="竹、苗", lo=11, hi=15, pops=(20, 20, 10), wx=("陰",), rh=83, **kw):
    return {"name": name, "lo": lo, "hi": hi, "pops": list(pops), "wx": list(wx), "rh": rh, **kw}


# 2027-01-02 05:42 排程（run 53203823087）：區間、三時段機率、夜雨觀測
JAN2 = [reg("北、桃", 12, 14, (60, 20, 20), night_rain=False),
        reg("竹、苗", 11, 15, (20, 20, 10), night_rain=False, felt=7),
        reg("中～嘉", 11, 18, (30, 10, 20), night_rain=True),
        reg("南高屏", 13, 22, (20, 10, 0), night_rain=False),
        reg("基、宜", 12, 14, (50, 20, 20), night_rain=True),
        reg("花、東", 14, 20, (20, 20, 20), night_rain=False)]


def weekly(day, lo, hi, pop, rh, wx="陰短暫雨"):
    def rows(key, value):
        return [{"t": f"{day}T06:00:00+08:00", "end": f"{day}T18:00:00+08:00", key: str(value)}]
    return {"最低溫度": rows("MinTemperature", lo), "最高溫度": rows("MaxTemperature", hi),
            "12小時降雨機率": rows("ProbabilityOfPrecipitation", pop),
            "平均相對濕度": rows("RelativeHumidity", rh), "天氣現象": rows("Weather", wx)}


class Calibration(unittest.TestCase):
    def test_jan1_wet_cold(self):
        self.assertEqual(morning.phrase(reg(lo=11, hi=14, pops=(20, 20, 20), rh=74, night_rain=True, felt=7)), "濕冷")

    def test_jan2_dry_cold(self):
        self.assertEqual(morning.phrase(JAN2[1]), "乾冷")

    def test_jan2_headline_matches_cell(self):
        said = fetch.town_insights(weekly("2027-01-02", 10, 14, 30, 83))["headline"]
        self.assertIn("竹東" + morning.phrase(JAN2[1]), said)
        self.assertNotIn("濕冷", said)


class OneRule(unittest.TestCase):
    def test_jan2_six_regions(self):
        self.assertEqual([morning.phrase(r) for r in JAN2], ["濕冷", "乾冷", "濕冷", "乾冷", "濕冷", "乾冷"])

    def test_same_input_same_word_in_every_region(self):
        for pops in ((20, 20, 20), (30, 10, 20), (50, 20, 20), (60, 20, 20)):
            for rh in (60, 83, 95):
                got = {morning.phrase(reg(n, pops=pops, rh=rh, night_rain=False, wx=("短暫雨",)))
                       for n, _ in morning.REGIONS}
                self.assertEqual(len(got), 1, (pops, rh, got))

    def test_thresholds(self):
        word = lambda pop, **kw: morning.phrase(reg(pops=(pop,) * 3, night_rain=False, **kw))
        self.assertEqual([word(p) for p in (0, 30, 40, 50, 60, 100)], ["乾冷", "乾冷", "寒冷", "寒冷", "濕冷", "濕冷"])

    def test_humidity_alone_never_wet(self):
        for rh in (80, 90, 100):
            self.assertEqual(morning.phrase(reg(rh=rh, night_rain=False)), "乾冷")

    def test_unknown_is_middle_level(self):
        self.assertEqual(morning.phrase(reg(pops=(None,) * 3)), "寒冷")
        self.assertEqual(morning.phrase(reg(felt=7)), "寒冷")          # 沒有夜雨觀測、體感代理成立
        self.assertEqual(morning.phrase(reg(felt=12)), "乾冷")

    def test_cold_cells_use_only_three_words(self):
        for lo in range(6, 15):
            for hi in range(lo, lo + 12):
                for pop in (0, 40, 70):
                    self.assertIn(morning.phrase(reg(lo=lo, hi=hi, pops=(pop,) * 3)), LEVELS, (lo, hi, pop))


class SiteHeadline(unittest.TestCase):
    """清晨早報的夜雨判定要帶到網站 headline。"""
    def run_relabel(self, day, cell, town):
        with tempfile.TemporaryDirectory() as tmp:
            site, state = os.path.join(tmp, "site"), os.path.join(tmp, "state")
            os.makedirs(site), os.makedirs(state)
            path = os.path.join(site, "forecast.json")
            morning.dump(path, {"weekly": {"ok": True, "data": town},
                                "insights": {"ok": True, "data": {"headline": "舊", "warning": "留著"}}})
            morning.dump(os.path.join(state, "state.json"), {"morning_snap": {"date": day, "regs": [cell]}})
            morning.relabel(site, state, datetime.fromisoformat(day + "T13:00:00+08:00"))
            return morning.load(path)["insights"]["data"]

    def test_jan1_headline_follows_morning_wet_cold(self):
        cell = reg(lo=11, hi=14, pops=(20, 20, 20), rh=74, night_rain=True)
        got = self.run_relabel("2027-01-01", cell, weekly("2027-01-01", 11, 14, 20, 74, "陰"))
        self.assertIn("竹東濕冷", got["headline"])
        self.assertEqual(got["warning"], "留著")

    def test_jan2_headline_dry_cold(self):
        got = self.run_relabel("2027-01-02", JAN2[1], weekly("2027-01-02", 10, 14, 30, 83))
        self.assertIn("竹東乾冷，10-14°", got["headline"])

    def test_town_and_region_rain_differ_still_one_word(self):
        cell = reg(pops=(50, 20, 20), night_rain=False)
        got = self.run_relabel("2027-01-02", cell, weekly("2027-01-02", 10, 14, 30, 83))
        self.assertIn("竹東寒冷", got["headline"])


if __name__ == "__main__":
    unittest.main()
