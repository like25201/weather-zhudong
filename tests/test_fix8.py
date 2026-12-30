"""低溫特報表：欄位彙整、標題、缺資料不出圖。"""
import os, sys, tempfile, unittest
from datetime import date, timedelta
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import warning_charts as wc

TODAY = date(2026, 12, 17)
NAMES = [n for _, ns in wc.REGIONS for n in ns]
HOME = [{"date": f"2026-12-{17+i}", "lo": lo, "hi": hi, "pop": pop}
        for i, (lo, hi, pop) in enumerate([(18,24,30),(18,26,20),(13,23,90),(10,14,None),(10,15,None),(11,21,None)])]


def county(lo=12, hi=20, wx="陰短暫雨"):
    el = {"最低溫度": [], "最高溫度": [], "天氣現象": []}
    for i in range(7):
        for h in ("06", "18"):
            t = f"{TODAY + timedelta(days=i)}T{h}:00:00+08:00"
            el["最低溫度"].append({"t": t, "MinTemperature": str(lo)})
            el["最高溫度"].append({"t": t, "MaxTemperature": str(hi)})
            el["天氣現象"].append({"t": t, "Weather": wx})
    return el


class TestColdChart(unittest.TestCase):
    def test_cell_and_missing(self):
        data = {n: county() for n in NAMES}
        self.assertEqual(wc.region_cell(data, ["新竹市", "新竹縣"], ["2026-12-20"]), (12, 20, "有雨"))
        data["新竹縣"] = county(wx="晴時多雲")
        self.assertEqual(wc.region_cell(data, ["新竹縣"], ["2026-12-20"])[2], "晴")
        del data["新竹市"]
        self.assertIsNone(wc.region_cell(data, ["新竹市", "新竹縣"], ["2026-12-20"]))

    def test_headline(self):
        self.assertEqual(wc.headline(HOME, TODAY), ("週日起轉冷", "竹東低溫 10°（12/20、21）"))
        self.assertIsNone(wc.headline([], TODAY))

    def test_render(self):
        try:
            wc._font(20)
        except Exception:
            self.skipTest("缺 Pillow 或字型")
        data = {n: county() for n in NAMES}
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "c.jpg")
            self.assertTrue(wc.render_cold(p, data, HOME, TODAY, "測試"))
            self.assertGreater(os.path.getsize(p), 10000)
            del data["花蓮縣"]                                  # 他區缺一縣市：照出並標示（任務 20261230-01）
            self.assertTrue(wc.render_cold(p, data, HOME, TODAY, "測試"))
            for n in ("新竹市", "新竹縣", "苗栗縣"):              # 竹苗整區缺：不出
                del data[n]
            self.assertFalse(wc.render_cold(p, data, HOME, TODAY, "測試"))


if __name__ == "__main__":
    unittest.main()
