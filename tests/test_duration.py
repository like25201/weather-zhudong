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
    def test_from_now_counts_until_warmer(self):
        self.assertEqual(insights.cold_duration(sec([13] * 30 + [14]), NOW), "竹東從現在起連續約 30 小時在 13° 以下")

    def test_later_start(self):
        self.assertEqual(insights.cold_duration(sec([16] * 16 + [12] * 40 + [15]), NOW),
                         "竹東 12/25 21 時起連續約 40 小時在 13° 以下")

    def test_threshold_of_24_hours(self):
        self.assertIsNone(insights.cold_duration(sec([12] * 23 + [15]), NOW))
        self.assertIn("約 24 小時", insights.cold_duration(sec([12] * 24 + [15]), NOW))

    def test_data_ends_while_still_cold(self):
        self.assertEqual(insights.cold_duration(sec([11] * 31), NOW),
                         "竹東從現在起連續至少約 30 小時在 13° 以下（預報只看到 12/26 11 時）")

    def test_three_hour_steps(self):
        self.assertIn("約 27 小時", insights.cold_duration(sec([12] * 9 + [15], step=3), NOW))

    def test_missing_value_or_gap_breaks_the_run(self):
        self.assertIsNone(insights.cold_duration(sec([12] * 20 + [None] + [12] * 20 + [15]), NOW))
        self.assertIsNone(insights.cold_duration(sec([12] * 10, step=6), NOW))

    def test_past_hours_not_counted(self):
        s = sec([12] * 30 + [15])
        self.assertIsNone(insights.cold_duration(s, NOW + timedelta(hours=10)))

    def test_unusable_data(self):
        cold = [12] * 30
        old = (NOW - timedelta(hours=13)).isoformat()
        for s in (None, {}, sec([]), sec(cold, ok=False), sec(cold, stale=True, fetched=old)):
            self.assertIsNone(insights.cold_duration(s, NOW))
        self.assertIsNotNone(insights.cold_duration(sec(cold, stale=True), NOW))


class Evening(unittest.TestCase):
    def text(self, temps):
        def no_net(*a):
            raise RuntimeError("測試不連網")
        return evening.compose({"hourly": sec(temps)}, NOW, "", no_net)[0]

    def test_line_only_when_long_enough(self):
        self.assertIn("低溫持續：竹東從現在起連續約 30 小時在 13° 以下", self.text([12] * 30 + [15]))
        self.assertNotIn("低溫持續", self.text([12] * 5 + [20] * 30))


if __name__ == "__main__":
    unittest.main()
