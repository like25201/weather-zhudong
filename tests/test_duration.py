"""20261224-03 寒冷持續時間判讀。"""
import os, sys, unittest
from datetime import datetime, timedelta
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import evening, fetch, insights

NOW = datetime(2026, 12, 25, 5, 40, tzinfo=fetch.TPE)
T0 = NOW.replace(minute=0)


def sec(temps, step=1, **extra):
    """temps[i] 是現在整點起第 i*step 小時的氣溫。"""
    rows = [{"t": (T0 + timedelta(hours=i * step)).isoformat(), "Temperature": None if v is None else str(v)}
            for i, v in enumerate(temps)]
    return {"ok": True, "fetched": NOW.isoformat(), "data": {"溫度": rows}, **extra}


class Duration(unittest.TestCase):
    def test_starting_this_hour_counts_to_last_cold_point(self):
        self.assertEqual(insights.cold_duration(sec([13] * 30 + [14]), NOW), "竹東自 12月25日 5 時起連續約 30 小時在 13° 以下")

    def test_later_start(self):
        self.assertEqual(insights.cold_duration(sec([16] * 16 + [12] * 40 + [15]), NOW),
                         "竹東自 12月25日 21 時起連續約 40 小時在 13° 以下")

    def test_threshold_of_24_hours(self):
        self.assertIsNone(insights.cold_duration(sec([12] * 23 + [15]), NOW))
        self.assertIn("約 24 小時", insights.cold_duration(sec([12] * 24 + [15]), NOW))

    def test_data_ends_while_still_cold(self):
        self.assertEqual(insights.cold_duration(sec([11] * 31), NOW),
                         "竹東自 12月25日 5 時起連續至少約 31 小時在 13° 以下（預報只看到 12月26日 11 時）")

    def test_three_hour_steps(self):
        self.assertIn("約 25 小時", insights.cold_duration(sec([12] * 9 + [15], step=3), NOW))

    def test_missing_value_or_gap_breaks_the_run(self):
        self.assertIsNone(insights.cold_duration(sec([12] * 20 + [None] + [12] * 20 + [15]), NOW))
        self.assertIsNone(insights.cold_duration(sec([12] * 10, step=6), NOW))

    def test_started_run_is_judged_on_the_whole_stretch(self):
        s = sec([15] + [12] * 31 + [15])
        self.assertEqual(insights.cold_duration(s, NOW + timedelta(hours=11)),
                         "竹東自 12月25日 6 時起已約 10 小時在 13° 以下、預計到 12月26日 12 時、整段約 31 小時")
        self.assertIsNone(insights.cold_duration(s, NOW + timedelta(hours=32)))     # 已回溫

    def test_started_before_the_data_says_at_least(self):
        self.assertEqual(insights.cold_duration(sec([12] * 31 + [15]), NOW + timedelta(hours=10)),
                         "竹東最晚自 12月25日 5 時起已至少約 10 小時在 13° 以下、預計到 12月26日 11 時、整段至少約 31 小時")

    def test_history_keeps_the_real_start(self):
        old = sec([15] + [12] * 31 + [15])
        new = {**old, "data": {"溫度": old["data"]["溫度"][20:]}}
        new["earlier"] = insights.cold_history(old, new)
        self.assertEqual(len(new["earlier"]), 20)                     # 含起點前那筆 15°
        self.assertEqual(insights.cold_duration(new, NOW + timedelta(hours=20)),
                         "竹東自 12月25日 6 時起已約 19 小時在 13° 以下、預計到 12月26日 12 時、整段約 31 小時")
        later = {**old, "data": {"溫度": old["data"]["溫度"][25:]}}   # 再下一輪：接得上上一輪的 earlier
        self.assertEqual(insights.cold_history(new, later)[0], old["data"]["溫度"][0])

    def test_history_dropped_when_not_contiguous(self):
        old, new = sec([12] * 5), sec([12] * 30)
        new["data"]["溫度"] = new["data"]["溫度"][12:]
        self.assertEqual(insights.cold_history(old, new), [])
        self.assertEqual(insights.cold_history(None, new), [])

    def test_unusable_data(self):
        cold = [12] * 30
        old = (NOW - timedelta(hours=13)).isoformat()
        for s in (None, {}, sec([]), sec(cold, ok=False), sec(cold, stale=True, fetched=old)):
            self.assertIsNone(insights.cold_duration(s, NOW))
        self.assertIsNotNone(insights.cold_duration(sec(cold, stale=True), NOW))


# 任務卡 20261224-03：forecast.json hourly（fetched 2026-12-24T23:11+08:00）竹東氣溫，時:°C
BOARD = {
    24: "18:21 19:20 20:20 21:20 22:20 23:20",
    25: "0:19 1:19 2:19 3:19 4:18 5:18 6:18 7:18 8:17 9:17 10:16 11:15 12:15 13:15 14:15 15:14 16:13 17:13 18:12 19:11 20:11 21:11 22:11 23:11",
    26: "0:11 1:11 2:10 3:10 4:10 5:10 6:10 9:10 12:11 15:11 18:9 21:8",
    27: "0:8 3:8 6:8 9:9 12:12 15:12 18:10 21:9",
    28: "0:9 3:9 6:8 9:13 12:19 15:19",
}


def board():
    rows = [{"t": datetime(2026, 12, d, int(h), tzinfo=fetch.TPE).isoformat(), "Temperature": v}
            for d, line in BOARD.items() for h, v in (p.split(":") for p in line.split())]
    return {"ok": True, "fetched": "2026-12-24T23:11:47+08:00", "data": {"溫度": rows}}


class BoardData(unittest.TestCase):
    """手算：≤13° 自 12/25 16:00 到 12/28 09:00，起訖差 65 小時、含頭尾 66 小時。"""

    def test_before_it_starts(self):
        for now in (datetime(2026, 12, 24, 23, 11, tzinfo=fetch.TPE), NOW):
            self.assertEqual(insights.cold_duration(board(), now), "竹東自 12月25日 16 時起連續約 66 小時在 13° 以下")

    def test_once_started(self):
        self.assertEqual(insights.cold_duration(board(), datetime(2026, 12, 26, 5, 40, tzinfo=fetch.TPE)),
                         "竹東自 12月25日 16 時起已約 13 小時在 13° 以下、預計到 12月28日 9 時、整段約 66 小時")


class Carry(unittest.TestCase):
    def test_fetch_carries_history_from_previous_round(self):
        import json, tempfile
        old = sec([15] + [12] * 31 + [15])
        new = {**old, "data": {"溫度": old["data"]["溫度"][20:]}}
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "forecast.json"), "w", encoding="utf-8") as f:
                json.dump({"hourly": old}, f)
            files = {"forecast.json": {"hourly": new}}
            fetch.carry_cold(files, d)
        self.assertEqual(len(files["forecast.json"]["hourly"]["earlier"]), 20)


class Evening(unittest.TestCase):
    def text(self, temps):
        def no_net(*a):
            raise RuntimeError("測試不連網")
        return evening.compose({"hourly": sec(temps)}, NOW, "", no_net)[0]

    def test_line_only_when_long_enough(self):
        self.assertIn("低溫持續：竹東自 12月25日 5 時起連續約 30 小時在 13° 以下", self.text([12] * 30 + [15]))
        self.assertNotIn("低溫持續", self.text([12] * 5 + [20] * 30))


if __name__ == "__main__":
    unittest.main()
