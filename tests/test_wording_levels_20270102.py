"""任務 20270102-03：早報判讀句與晚報結論行跟六區格同一套三級。
早報數值取自 2027-01-01／01-02 05:42 排程 log；晚報取自 01-02 晚上（看 01-03）排程 log。"""
import os, sys, unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
sys.path.insert(0, os.path.dirname(__file__))
import morning, verdict
from test_three_levels_20270102 import JAN2, reg


def hourly(day, temps, pop, rh):
    rows = lambda key, values: [{"t": f"{day}T{6 + 3 * i:02d}:00:00+08:00", key: str(v)} for i, v in enumerate(values)]
    n = len(temps)
    return {"ok": True, "data": {"溫度": rows("Temperature", temps),
                                 "3小時降雨機率": rows("ProbabilityOfPrecipitation", [pop] * n),
                                 "相對濕度": rows("RelativeHumidity", [rh] * n)}}


def jan2_lines(word, pop=30):
    """1/2 早報：竹東 10–14°、雨 30%、濕度 83%、體感 7°、和昨天差不到 2°。"""
    return morning.overview_lines(hourly("2027-01-02", [10, 12, 14, 14, 12, 11], pop, 83), "2027-01-02",
                                  [11, 15], [11, 15], word=word, felt=7, rained=False)


def evening(cell="乾冷", lo=9, hi=16, pops=(10, 10, 10, 10), taipei=12, alert=True,
            felt="凌晨體感約 6° 嚴寒（模式估算）", today=14, **kw):
    """預設值＝1/3 晚報實際值：竹東 9–16°、四時段 10%、台北 12°、橙色特報、竹苗格乾冷。"""
    card = {"lo": lo, "hi": hi, "pop_values": list(pops), "taipei_low": taipei, "today_hi": today, "felt": felt,
            "alert": {"state": "active" if alert else "none"},
            "regions": [{"name": "竹、苗", "word": cell}] if cell else [], **kw}
    return verdict.judge(card)["head"]


class MorningJudgement(unittest.TestCase):
    def test_jan2_judgement_matches_region_cell(self):
        word = morning.phrase(JAN2[1])
        self.assertEqual(word, "乾冷")
        out = jan2_lines(word)
        self.assertEqual(out[0], "竹東全天乾冷")
        self.assertNotIn("寒冷", "".join(out))

    def test_jan1_stays_wet_cold(self):
        word = morning.phrase(reg(lo=11, hi=14, pops=(20, 20, 20), rh=74, night_rain=True, felt=7))
        out = morning.overview_lines(hourly("2027-01-01", [13, 13, 13, 11, 11, 11], 20, 74), "2027-01-01",
                                     [15, 23], [11, 14], word=word, felt=7, rained=True)
        self.assertEqual(out[0], "竹東氣溫下降，全天濕冷")

    def test_middle_level_says_undecided(self):
        for word in ("寒冷", None):
            out = jan2_lines(word, pop=50)
            self.assertEqual(out[0], "竹東全天寒冷", word)
            self.assertTrue(out[2].startswith("另：乾濕未定、"), out)

    def test_undecided_survives_panel_trimming(self):
        from PIL import Image, ImageDraw
        d = ImageDraw.Draw(Image.new("RGB", (10, 10)))
        try:
            shown = morning.judgement_lines(d, jan2_lines("寒冷", pop=50))
        except OSError:
            self.skipTest("沒有字型")
        self.assertIn("乾濕未定", "".join(shown))

    def test_mild_day_rain_line_follows_cell(self):
        for word in ("乾冷", "寒冷"):
            out = morning.overview_lines(hourly("2027-01-02", [14, 16, 18, 18, 17, 16], 50, 85), "2027-01-02",
                                         [14, 18], [14, 18], word=word)
            self.assertNotIn("濕冷", "".join(out), word)


class EveningConclusion(unittest.TestCase):
    def test_jan3_cold_head_carries_cell_level(self):
        self.assertEqual(evening(), "強烈大陸冷氣團來襲，體感嚴寒，乾冷")

    def test_wet_cell(self):
        self.assertEqual(evening("濕冷", pops=(70, 70, 60, 70)), "強烈大陸冷氣團濕冷")

    def test_fifty_percent_is_not_wet_cold(self):
        for kw in (dict(), dict(alert=False, taipei=17, felt=None), dict(alert=False, taipei=17, felt=None, today=21)):
            head = evening("寒冷", pops=(50, 50, 50, 50), **kw)
            self.assertNotIn("濕冷", head)
            self.assertIn("寒冷（乾濕未定）", head)

    def test_cold_air_mass_no_pian_leng(self):
        head = evening(alert=False, taipei=13, felt=None, lo=11, hi=16, today=16)
        self.assertEqual(head, "大陸冷氣團影響，乾冷")

    def test_no_region_data_uses_same_thresholds(self):
        self.assertTrue(evening(None).endswith("乾冷"))
        self.assertTrue(evening(None, pops=(70, 70, 70, 70)).endswith("濕冷"))
        self.assertTrue(evening(None, pops=(None,) * 4).endswith("寒冷（乾濕未定）"))

    def test_outlook_wet_cold_needs_wet_threshold(self):
        day = lambda pop: {"lo": 12, "hi": 16, "pop": pop}
        self.assertEqual(verdict.outlook(day(50), day(50)), "持續有雨")
        self.assertEqual(verdict.outlook(day(60), day(60)), "持續濕冷")


if __name__ == "__main__":
    unittest.main()
