"""任務 20270102-03 瓜瓜 23:11 裁決問1–2：非冷天晚報濕冷只看整天雨 ≥60%；早報非整天冷判讀同一門檻。全部是模擬資料。"""
import os, sys, unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
sys.path.insert(0, os.path.dirname(__file__))
import evening_states, morning, verdict
from test_followup_20270102 import mild
from test_wording_levels_20270102 import hourly


class EveningOnlyRain(unittest.TestCase):
    """合併格的濕度／天氣現象／低溫端條件不套到晚報（晚報主標是單點判讀）。"""

    def test_1228_all_day_rain_sample_stays_wet_cold(self):
        num, what, kw = evening_states.NINE[2]
        self.assertEqual(kw.get("rh", 70), 70)      # 12/28 拍板樣本原值
        card, _, _ = evening_states.state(**kw)
        self.assertEqual(verdict.judge(card)["head"], "全天易雨、濕冷，沒有明顯雨停空檔")

    def test_no_extra_conditions(self):
        for kw in (dict(rh=70), dict(rh=None), dict(wx="陰"), dict(lo=18, hi=22)):
            self.assertEqual(mild((70,) * 4, **kw), "全天易雨、濕冷，沒有明顯雨停空檔", kw)

    def test_thresholds_remain(self):
        self.assertNotIn("濕冷", mild((70, 70, 59, 70), rh=90))
        self.assertNotIn("濕冷", mild((70,) * 4, lo=18, hi=23))

    def test_outlook(self):
        day = lambda pop, hi=20: {"lo": 16, "hi": hi, "pop": pop, "rh": 70, "wx": ["陰"]}
        self.assertEqual(verdict.outlook(day(60), day(60)), "持續濕冷")
        self.assertEqual(verdict.outlook(day(59), day(60)), "持續有雨")
        self.assertEqual(verdict.outlook(day(60, 23), day(60, 23)), "持續有雨")


def lines(pops, word="濕涼", rained=False, temps=(16, 18, 20, 20, 18, 17)):
    doc = hourly("2027-01-02", list(temps), 0, 85)
    for row, pop in zip(doc["data"]["3小時降雨機率"], pops):
        row["ProbabilityOfPrecipitation"] = str(pop)
    return morning.overview_lines(doc, "2027-01-02", [16, 20], [16, 20], word=word, rained=rained)


class MorningNotAllDayCold(unittest.TestCase):
    def test_50s_is_not_wet_cold(self):
        for word in ("濕涼", "稍涼"):
            for pops in ((50,) * 6, (20, 59, 20, 20, 20, 20)):
                out = lines(pops, word)
                self.assertIn("留意降雨", out[0], (word, pops))
                self.assertNotIn("濕冷", "".join(out), (word, pops))

    def test_60_is_wet_cold(self):
        self.assertIn("有雨時濕冷", lines((20, 60, 20, 20, 20, 20))[0])
        self.assertIn("全天濕冷", lines((60,) * 6)[0])

    def test_all_day_wording_needs_every_slot_60(self):
        out = lines((50, 50, 60, 50, 50, 50))[0]
        self.assertIn("有雨時濕冷", out)
        self.assertNotIn("全天", out)

    def test_night_rain_observed(self):
        self.assertIn("有雨時濕冷", lines((20, 55, 20, 20, 20, 20), rained=True)[0])

    def test_cell_without_wet_cold_wins(self):
        for word in ("寒冷", "乾冷"):
            self.assertNotIn("濕冷", "".join(lines((70,) * 6, word, rained=True)), word)


if __name__ == "__main__":
    unittest.main()
