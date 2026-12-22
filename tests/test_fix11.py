"""2026-12-20：快下雨提前量（外圍 20 km、門檻降一級、新舊規則日誌）＋地面圖規則判讀。"""
import json, os, sys, tempfile, unittest
from datetime import datetime, timedelta
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
sys.path.insert(0, os.path.dirname(__file__))
import fetch, radar, notify, synoptic
from test_radar import grid, NOW

TPE = fetch.TPE


class Wide(unittest.TestCase):
    def test_radar_wide_ring(self):
        far = radar.radar_section(grid(spot=(24.736 + 0.12, 121.090, 35)), NOW)      # 約 13 km
        self.assertEqual((far["max_dbz"], far["wide_dbz"]), (0.0, 35))
        out = radar.radar_section(grid(spot=(24.736 + 0.25, 121.090, 35)), NOW)      # 約 28 km
        self.assertEqual(out["wide_dbz"], 0.0)
        near = radar.radar_section(grid(spot=(24.736, 121.090, 35)), NOW)
        self.assertEqual((near["max_dbz"], near["wide_dbz"]), (35, 35))

    def test_log_has_summary_and_rule_fields(self):
        with tempfile.TemporaryDirectory() as d:
            lp = os.path.join(d, "n.json")
            orig = notify.send
            notify.send = lambda *a, **k: True
            try:
                radar.run_notify({"ok": True, "data": {"max_dbz": 26, "wide_dbz": 31}}, {"ok": True, "data": {"max_mm": 0.4}},
                                 os.path.join(d, "s.json"), {"NTFY_TOPIC": "t"}, NOW, log_path=lp)
            finally:
                notify.send = orig
            j = json.load(open(lp, encoding="utf-8"))
            e = j["log"][0]
            self.assertEqual((e["rule"], e["old_wet"], e["wet"], e["wide_dbz"]), (notify.RULE, False, True, 31))
            self.assertEqual(j["summary"]["only_new_wet"], 1)
            self.assertEqual(j["rules"]["old"]["dbz"], 30)


def st(lat, lon, pres, wdir, wind, gust=None, name="x"):
    return {"name": name, "lat": lat, "lon": lon, "pres": pres, "wdir": wdir, "wind": wind, "gust": gust}


def hourly(dirs, temps, pops=()):
    base = datetime(2026, 12, 20, 6, tzinfo=TPE)
    f = lambda arr, key: [{"t": (base + timedelta(hours=3 * i)).isoformat(), key: v, "end": None} for i, v in enumerate(arr)]
    return {"風向": f(dirs, "WindDirection"), "溫度": f(temps, "Temperature"),
            "3小時降雨機率": f(pops, "ProbabilityOfPrecipitation")}


class Judge(unittest.TestCase):
    now = datetime(2026, 12, 20, 7, 0, tzinfo=TPE)

    def stations(self, pres, wdir=45, wind=6, n=40):
        return [st(25.0 + i * 0.01, 121.5, pres - i * 0.1, wdir, wind) for i in range(n)]

    def test_no_data_says_nothing(self):
        self.assertEqual(synoptic.judge([], {}, "", self.now), [])
        self.assertEqual(synoptic.judge(self.stations(1010, wdir=180, wind=1), {}, "", self.now, obs_time=self.now), [])   # 低壓、無北風

    def test_strong_high_and_monsoon(self):
        out = synoptic.judge(self.stations(1028), {}, "", self.now, obs_time=self.now)
        self.assertTrue(out[0].startswith("冷氣團偏強") and "hPa" in out[0])
        self.assertTrue(any("東北季風影響" in s for s in out))

    def test_no_front_word_without_overview(self):
        h = hourly(["西南風", "西南風", "北風", "北風"], [20, 21, 17, 16])
        out = " ".join(synoptic.judge([], h, "多雲", self.now))
        self.assertIn("冷空氣預估此時抵達", out); self.assertNotIn("鋒面", out)

    def test_unknown_obs_time_not_used(self):
        self.assertEqual(synoptic.judge(self.stations(1028), {}, "", self.now, obs_time=None), [])

    def test_stale_obs_not_used(self):
        self.assertEqual(synoptic.judge(self.stations(1028), {}, "", self.now, obs_time=self.now - timedelta(hours=3)), [])

    def test_front_passage_time_from_forecast(self):
        h = hourly(["西南風", "西南風", "北風", "北風"], [20, 21, 17, 16])
        out = synoptic.judge([], h, "鋒面通過", self.now)
        self.assertTrue(any("鋒面預估此時通過" in s and "風向轉偏北" in s for s in out))
        # 一直都是東北風：沒有「轉向」，不編鋒面時間
        self.assertEqual(synoptic.judge([], hourly(["東北風"] * 4, [20] * 4), "鋒面通過", self.now), [])

    def test_no_invented_center_coordinates(self):
        out = " ".join(synoptic.judge(self.stations(1028), {}, "", self.now, obs_time=self.now))
        self.assertNotIn("°E", out); self.assertNotIn("中心", out)


if __name__ == "__main__":
    unittest.main()


class BarLayout(unittest.TestCase):
    def test_bars_grouped_tight(self):
        import morning
        gap = morning.BAR_STEP - 2 * morning.BAR_HALF
        self.assertTrue(2 <= gap <= 6)                                   # 三條靠攏
        self.assertGreater(1080 / 5 - 2 * morning.GROUP_HALF, 50)        # 組與組之間留白
        self.assertGreaterEqual(morning.BAR_STEP, 40)                    # 圓形早中晚標（直徑 40）不相碰
