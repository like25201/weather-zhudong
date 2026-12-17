"""修正包測試：早報結論行不切字、平行抓取單源降級、告警送失敗重試。"""
import json, os, sys, tempfile, time, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import fetch, health_alert

try:
    from PIL import Image, ImageDraw
    import morning
    HAS_PIL = True
except Exception:
    HAS_PIL = False


def has_font():
    try:
        morning.font(20, "Bold"); return True
    except Exception:
        return False


@unittest.skipUnless(HAS_PIL and has_font(), "缺 Pillow/字型")
class HeadlineFit(unittest.TestCase):
    def check(self, text):
        d = ImageDraw.Draw(Image.new("RGB", (1080, 10)))
        size, lines = morning.fit_headline(d, text)
        self.assertEqual("".join(lines), text)          # 不切字、不加省略號
        for ln in lines:
            self.assertLessEqual(d.textlength(ln, font=morning.font(size, "Bold")), 1040)
        return size, lines

    def test_20261215_real_headline(self):
        # 12/15 實測被切的那一行
        size, lines = self.check("東北季風影響；竹苗濕涼，16-21°；明天回暖，高溫升約 4°。今日最大雨量約 2mm（東北部）・雨勢：微")
        self.assertGreaterEqual(size, 22)                # 字不縮到手機看不清
        self.assertLessEqual(len(lines), 2)

    def test_short_and_very_long(self):
        self.assertEqual(self.check("竹苗濕涼，16-21°"), (25, ["竹苗濕涼，16-21°"]))
        size, lines = self.check("鋒面通過後東北季風明顯增強，北部及東半部整天濕涼有雨，沿海空曠地區留意強陣風，"
                                 "中南部日夜溫差大，週末另一波冷空氣南下，低溫下探十四度，請提前準備保暖衣物與雨具。")
        self.assertGreaterEqual(len(lines), 2)           # 折行而非切字


class ParallelDegrade(unittest.TestCase):
    def test_single_source_timeout_degrades_not_blocks(self):
        def f(ds, p):
            if ds == "O-A0002-001":
                time.sleep(0.6); raise RuntimeError("TimeoutError")
            time.sleep(0.3)
            if ds.startswith("O-"):
                return {"Station": []}
            if ds.startswith("W-"):
                return {"TropicalCyclones": {}}
            raise ValueError("找不到竹東鎮")
        # weather_stations 空清單會被 section 判空；用真站資料改走 obs 成功路徑
        sys.path.insert(0, os.path.dirname(__file__)); import test_fetch
        def f2(ds, p):
            if ds == "O-A0002-001":
                time.sleep(0.6); raise RuntimeError("TimeoutError")
            time.sleep(0.3)
            if ds.startswith("O-"):
                return {"Station": [test_fetch.st(WeatherElement={"AirTemperature": "20"})]}
            if ds.startswith("W-"):
                return {"TropicalCyclones": {}}
            raise ValueError("找不到竹東鎮")
        t0 = time.monotonic(); out = fetch.build(f2); elapsed = time.monotonic() - t0
        self.assertTrue(out["obs.json"]["weather"]["ok"])
        self.assertFalse(out["obs.json"]["rain"]["ok"])   # 單源失敗只降該段
        self.assertLess(elapsed, 1.5)                     # 平行：串行需 >2 秒

    def test_merge_old_marks_stale(self):
        files = {"obs.json": {"weather": {"ok": False, "fetched": "2026-12-15T01:10:00+08:00", "error": "TimeoutError", "data": None},
                              "rain": {"ok": True, "fetched": "x", "data": [1]}}}
        with tempfile.TemporaryDirectory() as td:
            json.dump({"weather": {"ok": True, "fetched": "2026-12-15T00:50:00+08:00", "data": [{"id": "A"}]},
                       "rain": {"ok": True, "fetched": "old", "data": [9]}},
                      open(os.path.join(td, "obs.json"), "w"))
            self.assertEqual(fetch.merge_old(files, td), 1)
        w = files["obs.json"]["weather"]
        self.assertTrue(w["ok"] and w["stale"])
        self.assertEqual(w["fetched"], "2026-12-15T00:50:00+08:00")  # 保留舊時間，前端才看得出過舊
        self.assertEqual(files["obs.json"]["rain"]["data"], [1])      # 新資料不被舊的蓋掉


class HealthAlertRetry(unittest.TestCase):
    def test_send_failure_not_throttled(self):
        sent = []
        orig = health_alert.notify.send
        try:
            health_alert.notify.send = lambda env, text, key: sent.append(text) or False
            with tempfile.TemporaryDirectory() as td:
                path = os.path.join(td, "alert-state.json")
                health_alert.main([path, "fail"], env={"HEALTH_ALERT_PUSH": "1"})
                state = json.load(open(path))
                self.assertIsNone(state["alerted_at"])    # 送失敗不記節流
                health_alert.main([path, "fail"], env={"HEALTH_ALERT_PUSH": "1"}) # 下一輪會再試
                self.assertEqual(len(sent), 2)
                health_alert.notify.send = lambda env, text, key: True
                health_alert.main([path, "fail"], env={"HEALTH_ALERT_PUSH": "1"})
                self.assertIsNotNone(json.load(open(path))["alerted_at"])  # 送成功才節流
        finally:
            health_alert.notify.send = orig


if __name__ == "__main__":
    unittest.main()
