"""2026-12-20：快下雨提前量（外圍 20 km、門檻降一級、新舊規則日誌）＋地面圖規則判讀。"""
import json, os, re, sys, tempfile, unittest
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

    def j(self, stations=(), h=None, ov="", **kw):
        return synoptic.judge(list(stations), h or {}, ov, self.now, obs_time=self.now, **kw)

    def test_no_data_says_nothing(self):
        self.assertEqual(synoptic.judge([], {}, "", self.now), [])
        self.assertEqual(self.j(self.stations(1010, wdir=180, wind=1)), [])   # 低壓、無北風

    def test_strong_high_has_numbers(self):
        out = self.j(self.stations(1028))
        self.assertEqual(len(out), 1)
        self.assertTrue(re.match(r"冷高壓偏強：氣壓 102\d hPa、東北風", out[0]), out)
        self.assertEqual(self.j(self.stations(1022)), [])           # 沒達 1024 不講偏強
        self.assertEqual(self.j(self.stations(1028, wdir=180)), [])  # 氣壓高但不是偏北風：不講冷高壓

    def test_high_moves_east_warming(self):
        h = hourly(["東北風", "東北風", "東南風", "東南風"], [16, 17, 19, 21])
        out = self.j(self.stations(1026), h)
        self.assertTrue(out[0].startswith("高壓東移回暖：") and "風向轉東南" in out[0] and "升溫 4°" in out[0], out)
        # 風向轉了但沒升溫：不說回暖，也不退回偏強（同一時刻互斥）
        h2 = hourly(["東北風", "東北風", "東南風", "東南風"], [16, 16, 16, 16])
        self.assertEqual(self.j(self.stations(1026), h2), [])

    def test_front_needs_word_and_basis(self):
        h = hourly(["西南風", "西南風", "北風", "北風"], [20, 21, 17, 16], pops=[20, 70, 80, 20])
        out = self.j([], h, "鋒面通過")
        self.assertEqual(len(out), 1)
        self.assertTrue(out[0].startswith("鋒面通過轉濕冷：") and "降雨機率 80%" in out[0] and "風向轉北" in out[0], out)
        self.assertEqual(self.j([], h, "多雲"), [])                  # 概況沒提鋒面：不生成
        dry = hourly(["西南風", "西南風", "北風", "北風"], [20, 21, 17, 16], pops=[10, 10, 10, 10])
        out = self.j([], dry, "鋒面通過")
        self.assertTrue(out and out[0].startswith("鋒面通過轉冷：") and "降溫" in out[0], out)
        self.assertEqual(self.j([], hourly(["東北風"] * 4, [20] * 4, pops=[10] * 4), "鋒面通過"), [])   # 沒雨沒轉向沒依據

    def test_windward_short_rain(self):
        out = self.j(self.stations(1018), windward_pop=40)
        self.assertEqual(len(out), 1)
        self.assertTrue(out[0].startswith("東北季風迎風面短暫雨：") and "40%" in out[0], out)
        self.assertEqual(self.j(self.stations(1018), windward_pop=20), [])
        self.assertEqual(self.j(self.stations(1018), windward_pop=80), [])
        self.assertEqual(self.j([], windward_pop=40), [])            # 沒測站風：不講季風

    def test_dry_cold_clear(self):
        h = hourly(["東北風"] * 4, [13, 14, 15, 15], pops=[10, 10, 10, 10])
        base = datetime(2026, 12, 20, 6, tzinfo=TPE)
        h["相對濕度"] = [{"t": (base + timedelta(hours=i)).isoformat(), "RelativeHumidity": "60", "end": None} for i in range(12)]
        h["天氣現象"] = [{"t": (base + timedelta(hours=3 * i)).isoformat(), "Weather": "晴", "end": None} for i in range(4)]
        out = self.j([], h)
        self.assertEqual(len(out), 1)
        self.assertTrue(out[0].startswith("乾冷轉晴：") and "降雨機率 10%" in out[0] and "濕度 60%" in out[0], out)
        h["相對濕度"] = [{**r, "RelativeHumidity": "90"} for r in h["相對濕度"]]
        self.assertEqual(self.j([], h), [])                          # 濕度高：不說乾冷

    def test_unknown_obs_time_not_used(self):
        self.assertEqual(synoptic.judge(self.stations(1028), {}, "", self.now, obs_time=None), [])

    def test_stale_obs_not_used(self):
        self.assertEqual(synoptic.judge(self.stations(1028), {}, "", self.now, obs_time=self.now - timedelta(hours=3)), [])

    def test_no_invented_center_coordinates(self):
        out = " ".join(self.j(self.stations(1028), windward_pop=40))
        self.assertNotIn("°E", out); self.assertNotIn("中心", out)

    def test_every_sentence_has_a_number(self):
        h = hourly(["東北風", "東北風", "東南風", "東南風"], [16, 17, 19, 21], pops=[40, 70, 80, 20])
        for out in (self.j(self.stations(1028), h, "鋒面", windward_pop=40), self.j([], h, "鋒面")):
            for s in out:
                self.assertTrue(re.search(r"\d", s), s)


class BarLayout(unittest.TestCase):
    def test_bars_grouped_tight(self):
        import morning
        gap = morning.BAR_STEP - 2 * morning.BAR_HALF
        self.assertTrue(2 <= gap <= 6)                                   # 三條靠攏
        self.assertGreaterEqual(1080 / len(morning.REGIONS) - 2 * morning.GROUP_HALF, 40)        # 組與組之間留白
        self.assertGreaterEqual(morning.BAR_STEP, 40)                    # 圓形早中晚標（直徑 40）不相碰
