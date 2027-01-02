"""合併格（中～嘉、南高屏）的冷天用詞。"""
import os, sys, unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

import morning

NAMES = [n for n, _ in morning.REGIONS]


def reg(name, lo=12, hi=15, pops=(30, 30, 30), wx=("多雲",), rh=90):
    return {"name": name, "lo": lo, "hi": hi, "pops": list(pops), "wx": list(wx), "rh": rh}


class CentralSouth(unittest.TestCase):
    """任務 20270102-02：冷天合併格不另立門檻，和其他格同一套三級。"""
    def test_same_rule_as_other_regions(self):
        wx = ["多雲短暫雨"] + ["多雲"] * 8
        words = {morning.phrase(reg(n, wx=wx)) for n in NAMES}
        self.assertEqual(words, {"乾冷"})

    def test_humidity_and_weather_text_do_not_make_wet_cold(self):
        P = lambda **k: morning.phrase(reg("中～嘉", **k))
        self.assertEqual(P(wx=["陰短暫雨"] * 4), "乾冷")
        self.assertEqual(P(pops=(70, 70, 70)), "濕冷")
        self.assertEqual(P(pops=(50, 10, 10)), "寒冷")
        self.assertEqual(P(rh=None), "乾冷")

    def test_other_words(self):
        self.assertEqual(morning.phrase(reg("中～嘉", lo=11, hi=17)), "乾冷")
        self.assertEqual(morning.phrase(reg("中～嘉", lo=16, hi=21, pops=(60, 0, 0))), "稍涼")   # 非冷天仍用 20261225-01 較嚴門檻
        self.assertEqual(morning.phrase(reg("中～嘉", lo=None, hi=None, pops=(), wx=())), "無資料")


if __name__ == "__main__":
    unittest.main()
