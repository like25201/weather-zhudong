"""2026-12-25 任務卡 20261225-01：合併格的「濕冷」判定（20261229-01 起中～屏拆成中～嘉、南高屏）。"""
import os, sys, unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

import morning

NAMES = [n for n, _ in morning.REGIONS]


def reg(name, lo=12, hi=15, pops=(30, 30, 30), wx=("多雲",), rh=90):
    return {"name": name, "lo": lo, "hi": hi, "pops": list(pops), "wx": list(wx), "rh": rh}


class CentralSouth(unittest.TestCase):
    def test_minor_rain_is_not_wet_cold_only_for_central_south(self):
        wx = ["多雲短暫雨"] + ["多雲"] * 8
        words = {n: morning.phrase(reg(n, wx=wx)) for n in NAMES}
        self.assertEqual([words.pop(n) for n in morning.MERGED], ["偏冷", "偏冷"])
        self.assertEqual(set(words.values()), {"濕冷"})

    def test_wet_cold_needs_both_humidity_and_rain(self):
        P = lambda **k: morning.phrase(reg("中～嘉", **k))
        rain = ["陰短暫雨"] * 3 + ["陰"]
        self.assertEqual(P(wx=rain), "濕冷")
        self.assertEqual(P(wx=rain, rh=70), "偏冷")                    # 有雨不夠濕
        self.assertEqual(P(wx=["陰短暫雨", "陰"]), "偏冷")             # 剛好一半不算過半
        self.assertEqual(P(pops=(70, 70, 70)), "偏冷")                 # 只有降雨機率高
        self.assertEqual(P(rh=70), "乾冷")
        self.assertEqual(P(rh=None), "乾冷")

    def test_other_words(self):
        self.assertEqual(morning.phrase(reg("中～嘉", lo=11, hi=17)), "夜晨寒冷")
        self.assertEqual(morning.phrase(reg("中～嘉", lo=16, hi=21, pops=(60, 0, 0))), "稍涼")
        self.assertEqual(morning.phrase(reg("中～嘉", lo=None, hi=None, pops=(), wx=())), "無資料")


if __name__ == "__main__":
    unittest.main()
