"""任務 20270102-02 裁決第 3 點：非冷天的合併格（中～嘉、南高屏）沿用 20261225-01 較嚴濕冷門檻；冷天六區同一套。"""
import os, sys, unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

import morning

RAINY = ["陰短暫雨"] * 3 + ["陰"]


def reg(name, lo=16, hi=21, pops=(60, 0, 0), wx=("多雲",), rh=90):
    return {"name": name, "lo": lo, "hi": hi, "pops": list(pops), "wx": list(wx), "rh": rh}


class MergedMild(unittest.TestCase):
    def test_wet_cold_needs_humidity_and_rain_over_half(self):
        for name in morning.MERGED:
            P = lambda **k: morning.phrase(reg(name, **k))
            self.assertEqual(P(wx=RAINY), "濕冷", name)
            self.assertEqual(P(), "稍涼", name)                           # 只有降雨機率高
            self.assertEqual(P(wx=RAINY, rh=70), "稍涼", name)            # 有雨不夠濕
            self.assertEqual(P(wx=["陰短暫雨", "陰"]), "稍涼", name)      # 剛好一半不算過半
            self.assertEqual(P(rh=None, wx=RAINY), "稍涼", name)

    def test_other_regions_unchanged(self):
        for name, _ in morning.REGIONS:
            if name not in morning.MERGED:
                self.assertEqual(morning.phrase(reg(name)), "濕冷", name)

    def test_cold_day_same_rule_everywhere(self):
        for lo, hi in ((14, 21), (16, 18), (12, 15)):                      # 低溫端 ≤14° 或高溫 ≤18°
            got = {morning.phrase(reg(n, lo=lo, hi=hi)) for n, _ in morning.REGIONS}
            self.assertEqual(got, {"濕冷"}, (lo, hi))


if __name__ == "__main__":
    unittest.main()
