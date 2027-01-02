"""任務 20270102-03 瓜瓜 21:11 裁決問 2–4：體感詞「偏寒」、寒流／鋒面判讀與非冷天晚報的濕冷門檻 60%。"""
import os, sys, unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
sys.path.insert(0, os.path.dirname(__file__))
import feel, synoptic, verdict
import test_fix11
from test_fix11 import hourly, st
from test_wording_levels_20270102 import evening

NOW = test_fix11.Judge.now
MON = [st(25.0 + i * 0.01, 121.5, 1020, 45, 6) for i in range(40)]


def front(pop, shift=True, **kw):
    dirs = ["西南風", "西南風", "北風", "北風"] if shift else ["北風"] * 4
    temps = [20, 21, 17, 16] if shift else [18] * 4
    return synoptic.judge([], hourly(dirs, temps, pops=[20, pop, pop, 20]), "鋒面通過", NOW, **kw)[0]


def wave(pop, **kw):
    h = hourly(["東北風"] * 4, [10, 11, 12, 12], pops=[pop] * 4)
    return synoptic.judge(MON, h, "", NOW, obs_time=NOW, cold_wave=True, **kw)[0]


class FeltWord(unittest.TestCase):
    def test_jan2_evening_7_is_pian_han(self):
        """1/2 實例：「晚上體感約 7°」與乾冷格同圖，不得再寫「寒冷」。"""
        self.assertEqual(feel.phrase((7, "晚上"), 12), "晚上體感約 7° 偏寒（模式估算）")
        self.assertEqual(feel.phrase((10, "清晨"), 10), "清晨體感約 10° 偏寒（模式估算）")

    def test_yan_han_stays(self):
        self.assertEqual(feel.phrase((6, "清晨"), 9), "清晨體感約 6° 嚴寒（模式估算）")


class SynopticWetCold(unittest.TestCase):
    def test_front_50s_is_not_wet_cold(self):
        for pop in (50, 59):
            said = front(pop)
            self.assertTrue(said.startswith("鋒面通過轉冷、留意降雨："), said)
            self.assertNotIn("濕冷", said)
        self.assertTrue(front(55, shift=False).startswith("鋒面通過、留意降雨："))

    def test_front_60_is_wet_cold(self):
        self.assertTrue(front(60).startswith("鋒面通過轉濕冷："))

    def test_front_follows_cell(self):
        for word in ("寒冷", "乾冷"):
            self.assertNotIn("濕冷", front(80, word=word), word)
        self.assertIn("濕冷", front(50, word="濕冷", rained=True))

    def test_cold_wave(self):
        self.assertNotIn("濕冷", wave(55))
        self.assertIn("留意降雨", wave(55))
        self.assertIn("有雨濕冷", wave(60))
        self.assertIn("有雨濕冷", wave(50, word="濕冷", rained=True))
        self.assertNotIn("濕冷", wave(80, word="寒冷"))


def mild(pops, lo=16, hi=20, rh=90, wx="短暫陣雨", **kw):
    kw.setdefault("today", hi)
    return evening(None, lo=lo, hi=hi, pops=pops, rh=rh, wx=[wx] * 4, alert=False, taipei=17, felt=None, **kw)


class MildEvening(unittest.TestCase):
    def test_all_day_50s_is_damp_cool(self):
        self.assertEqual(mild((50, 50, 50, 50)), "全天易雨、濕涼，沒有明顯雨停空檔")
        self.assertNotIn("濕冷", mild((70, 70, 59, 70)))

    def test_all_day_60_wet_is_wet_cold(self):
        self.assertEqual(mild((60, 70, 60, 70)), "全天易雨、濕冷，沒有明顯雨停空檔")

    def test_not_looser_than_merged_cell(self):
        for kw in (dict(rh=79), dict(rh=None), dict(wx="陰"), dict(lo=18)):
            self.assertNotIn("濕冷", mild((70,) * 4, **kw), kw)

    def test_turning_cold_and_cold_air(self):
        self.assertEqual(mild((50,) * 4, today=25), "明天明顯轉冷，整天濕涼")
        head = evening(None, lo=15, hi=20, pops=(70, 10, 10, 10), rh=90, wx=["短暫陣雨"] * 4, taipei=12, felt=None,
                       alert=False, today=20)
        self.assertEqual(head, "強烈大陸冷氣團濕涼")

    def test_outlook(self):
        day = lambda pop, **kw: {"lo": 16, "hi": 20, "pop": pop, "rh": 90, "wx": ["短暫陣雨"], **kw}
        self.assertEqual(verdict.outlook(day(50), day(50)), "持續有雨")
        self.assertEqual(verdict.outlook(day(60), day(60)), "持續濕冷")
        self.assertEqual(verdict.outlook(day(60), day(60, rh=70)), "持續有雨")


if __name__ == "__main__":
    unittest.main()
