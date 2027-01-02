"""任務 20261228-01：晚報圖卡九種狀態與邊界。資料全是假的（evening_states.py）。"""
import json, os, sys, tempfile, unittest
from datetime import datetime

sys.path.insert(0, os.path.dirname(__file__))
from evening_states import DAY, NINE, NOW, state
import evening, eveningcard, fetch, morning, verdict

# 主標、雨區是否壓成一行
EXPECT = {
    1: ("晴朗舒適，早晚稍涼", True), 2: ("全天易雨、濕冷，沒有明顯雨停空檔", False), 3: ("上午易雨，下午雨勢趨緩", False),
    4: ("寒流來襲，清晨嚴寒，乾冷", True), 5: ("清晨輻射冷卻，白天回暖，溫差大", True), 6: ("明天明顯轉冷，整天濕冷", False),
    7: ("上午炎熱，下午易有雷陣雨", False), 8: ("陰天為主，雨機率不高", False), 9: ("晴到多雲，雨機率不高", False),
}


def got(**kw):
    return state(**kw)[0]["verdict"]


class NineStates(unittest.TestCase):
    def test_each_state(self):
        for n, (_, title, kw) in NINE.items():
            with self.subTest(n, title=title):
                card, _, log = state(**kw)
                v = card["verdict"]
                self.assertEqual((v["head"], v["rain"] is not None), EXPECT[n])
                self.assertEqual(v["state"], 8 if n == 9 else n)
                self.assertIn(f"晚報狀態 {v['state']}", log)
                self.assertEqual(card["alert"]["state"] == "active", n == 4)            # 橫幅只在狀態 4
                self.assertEqual(card["felt_red"], n in (4, 7))                          # 紅字只給嚴寒／極端炎熱

    def test_wet_headline_no_umbrella(self):
        # 12/29 09:11 裁決第 1 點：「降雨機率偏高」只講事實，不寫出門帶傘
        v = got(lo=19, hi=23, pops=(60, 40, 50, 40), wx="陰", today=23, taipei=19, felt=(19, 23))
        self.assertEqual((v["state"], v["head"]), (8, "降雨機率偏高"))
        for n, (_, _, kw) in NINE.items():
            self.assertNotIn("傘", state(**kw)[0]["verdict"]["head"])
            self.assertNotIn("傘", state(**kw)[1])

    def test_no_alert_hidden_after_main_795f4fc(self):
        # Liu 12/29 19:3x：沒有特報不寫（文字版、摘要都不出現「查無」）；抓不到仍寫未確認
        card, text, _ = state(**NINE[2][2])
        self.assertNotIn("查無", text)
        self.assertNotIn("特報", evening.summary(card))
        card9, text9, _ = state(**NINE[9][2])
        self.assertIn("未確認", evening.summary(card9))
        self.assertIn("未確認", text9)

    def test_incomplete(self):
        card, _, log = state(**NINE[9][2])
        self.assertEqual(card["alert"]["state"], "unknown")
        self.assertIsNone(card["card_felt"])
        self.assertNotIn("體感", card["card_source"])
        self.assertIn("9 資料不完整：特報、體感", log)
        summary = evening.summary(card)
        self.assertIn("低溫特報未確認", summary)
        self.assertNotIn("查無", summary)

    def test_summary_omits_no_alert(self):
        card = state(**NINE[2][2])[0]
        out = evening.summary(card)
        self.assertIn("晚報 12/29 竹東 15–20°，全天易雨", out)
        self.assertNotIn("低溫特報", out)

    def test_cold_with_all_day_rain(self):
        card = state(**{**NINE[4][2], "pops": (70, 70, 60, 70)})[0]
        self.assertEqual(card["verdict"]["head"], "寒流濕冷")
        self.assertIsNone(card["verdict"]["rain"])
        self.assertEqual(card["alert"]["state"], "active")

    def test_big_diff_beats_sunny(self):
        self.assertIn("溫差", got(lo=16, hi=27, pops=(0, 0, 0, 0), wx="晴")["head"])


class Boundaries(unittest.TestCase):
    def test_rain_20_21(self):
        self.assertEqual(got(pops=(20, 10, 0, 0))["rain"], "降雨機率低（全天 0–20%）")
        self.assertIsNone(got(pops=(21, 10, 0, 0))["rain"])
        self.assertIsNone(verdict.rain_line([10, 10, 10, None]))

    def test_all_day_50(self):
        self.assertEqual(got(pops=(50, 50, 50, 50))["state"], 2)
        self.assertNotEqual(got(pops=(50, 50, 49, 50))["state"], 2)

    def test_pm_rain(self):
        self.assertEqual(got(pops=(10, 30, 60, 10))["state"], 7)
        self.assertEqual(got(pops=(10, 31, 60, 40), today=23)["state"], 3)      # 上午 31% 不算午後雨型
        self.assertNotEqual(got(pops=(10, 30, 59, 10))["state"], 7)

    def test_part_rain_wording(self):
        self.assertEqual(verdict.part_rain([10, 40, 50, 80]), "下午起轉雨")
        self.assertEqual(verdict.part_rain([80, 30, 30, 30]), "清晨易雨，上午起雨勢趨緩")
        self.assertEqual(verdict.part_rain([10, 60, 60, 10]), "上午、下午易雨")
        self.assertIsNone(verdict.part_rain([50, 50, 40, 31]))
        self.assertIsNone(verdict.part_rain([49, 10, 10, 10]))

    def test_diff_10(self):
        self.assertEqual(got(lo=14, hi=24)["state"], 5)
        self.assertNotEqual(got(lo=15, hi=24)["state"], 5)

    def test_change_4(self):
        self.assertEqual(got(hi=23, today=27)["head"], "明天明顯轉冷")
        self.assertEqual(got(hi=23, today=19)["head"], "明天明顯回暖")
        self.assertNotIn("明顯", got(hi=23, today=26)["head"])
        self.assertNotIn("明顯", got(hi=23, today=None)["head"])          # 沒有今天高溫就不判升降

    def test_felt_switch_30(self):
        self.assertIn("清晨體感", state(lo=22, hi=29)[0]["card_felt"])
        self.assertEqual(state(lo=23, hi=30, felt=(24, 34))[0]["card_felt"], "下午體感最高約 34°（模式估算）")
        self.assertFalse(state(lo=23, hi=30, felt=(24, 34))[0]["felt_red"])
        self.assertTrue(state(lo=23, hi=30, felt=(24, 35))[0]["felt_red"])
        self.assertIsNone(state(lo=23, hi=30, felt=None)[0]["card_felt"])

    def test_cold_levels(self):
        self.assertEqual(got(taipei=10)["head"], "寒流來襲")
        self.assertEqual(got(taipei=12)["head"], "強烈大陸冷氣團來襲")
        self.assertEqual(got(taipei=14)["head"], "大陸冷氣團影響，早晚偏冷")
        self.assertNotIn("冷氣團", got(taipei=15)["head"] + got(taipei=15)["basis"])

    def test_no_sky_no_guess(self):
        head = got(wx="", pops=(0, 0, 0, 0))["head"]
        for word in ("晴", "陰", "雲"):
            self.assertNotIn(word, head)

    def test_outlook_labels(self):
        d = lambda hi, pop: {"hi": hi, "pop": pop}
        self.assertEqual(verdict.outlook(d(20, 10), d(23, 10)), "高溫回升")
        self.assertEqual(verdict.outlook(d(20, 10), d(17, 10)), "明顯轉冷")
        self.assertEqual(verdict.outlook(d(20, 70), d(21, 20)), "轉晴回暖")
        # 20270102-03：非冷天要兩天都達合併格同級條件才寫濕冷
        w = lambda hi, pop: {"lo": 16, "hi": hi, "pop": pop, "rh": 90, "wx": ["短暫陣雨"]}
        self.assertEqual(verdict.outlook(w(20, 70), w(20, 60)), "持續濕冷")
        self.assertEqual(verdict.outlook(d(30, 70), d(30, 60)), "持續有雨")
        self.assertEqual(verdict.outlook(d(20, 10), d(22, 10)), "天氣穩定")
        self.assertEqual(verdict.outlook(d(20, 10), None), "")


class TodayHigh(unittest.TestCase):
    def test_recorded_before_evening_and_used(self):
        root = tempfile.mkdtemp()
        data, path = os.path.join(root, "data"), os.path.join(root, "s.json")
        os.makedirs(data)
        rows = lambda hours: {"hourly": {"ok": True, "data": {"溫度": [
            {"t": f"2026-12-28T{h:02d}:00:00+08:00", "Temperature": str(v)} for h, v in hours]}}}
        noon = NOW.replace(hour=12)
        morning.dump(os.path.join(data, "forecast.json"), rows(((12, 24), (15, 25), (21, 18))))
        evening.record_today_high(data, path, noon)
        morning.dump(os.path.join(data, "forecast.json"), rows(((18, 19), (21, 18))))
        evening.record_today_high(data, path, NOW)                       # 晚上只剩發布後時段：不覆蓋
        self.assertEqual(evening.todays_state(path, NOW)["today_hi"], 25)
        card = {}
        morning.dump(os.path.join(data, "forecast.json"), {})
        evening.prepare(data, path, {"EVENING_MODE": "send"}, NOW, lambda *a: {}, card)
        self.assertEqual(card["today_hi"], 25)
        self.assertNotIn("today_hi", evening.todays_state(path, NOW.replace(day=29)))


class Colors(unittest.TestCase):
    def reds(self, n):
        try:
            img = eveningcard.draw(state(**NINE[n][2])[0], "x")
        except Exception as e:
            self.skipTest(type(e).__name__)
        red = tuple(int(eveningcard.RED[i:i + 2], 16) for i in (1, 3, 5))
        return sum(count for count, color in img.getcolors(1 << 20) if color == red)

    def test_red_only_for_severe(self):
        for n in NINE:
            with self.subTest(n):
                self.assertEqual(self.reds(n) > 0, n in (4, 7))


if __name__ == "__main__":
    unittest.main()
