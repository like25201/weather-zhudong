# -*- coding: utf-8 -*-
"""任務 20270102-01：提前預警只講天氣事實，不寫衣著／裝備提醒。"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import insights

WORDS = ("添衣", "加衣", "加一件", "多穿", "穿", "衣", "外套", "保暖", "傘", "雨具")


def day(date, lo, hi, pop):
    return {"date": date, "lo": lo, "hi": hi, "pop": pop, "rh": 80, "wx": []}


class TestWarningStatesFactsOnly(unittest.TestCase):
    def check(self, warn):
        for text in [warn["text"]] + [it["text"] for it in warn["items"]]:
            self.assertEqual([w for w in WORDS if w in text], [], text)
            self.assertNotIn("，請", text)

    def test_original_case_20270102(self):
        # 2027-01-02 早報實收：1/5 高溫降約 4°、降雨機率升至 70%
        days = [day("2027-01-02", 15, 22, 20), day("2027-01-03", 15, 22, 20),
                day("2027-01-04", 15, 22, 20), day("2027-01-05", 15, 18, 70)]
        warn = insights.early_warning(days)
        self.assertEqual([it["text"] for it in warn["items"]],
                         ["1/5 竹東一帶將有明顯變化（高溫降約 4°、降雨機率升至 70%）。"])
        self.check(warn)

    def test_cold_and_cold_air(self):
        # 低溫＋降溫＋台北冷空氣等級三種同時觸發
        days = [day("2027-01-02", 16, 22, 20), day("2027-01-03", 11, 15, 80)]
        warn = insights.early_warning(days, taipei={"2027-01-03": 11})
        self.assertIn("低溫約 11°", warn["text"])
        self.assertIn("大陸冷氣團", warn["text"])
        self.check(warn)


if __name__ == "__main__":
    unittest.main()
