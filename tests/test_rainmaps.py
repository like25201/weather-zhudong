"""首頁逐日雨區圖：格點解析、藥丸取當日值、快取與失敗沿用。"""
import io, json, os, sys, tempfile, unittest
from datetime import date, datetime, timedelta
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import fetch
import rainmaps as rm
import warning_charts as wc

TODAY = date(2026, 12, 17)
NOW = datetime(2026, 12, 17, 18, 0, tzinfo=fetch.TPE)
DAYS = [(TODAY + timedelta(days=i)).isoformat() for i in range(7)]


def county():
    el = {"最低溫度": [], "最高溫度": [], "天氣現象": []}
    for i, day in enumerate(DAYS):
        t = day + "T06:00:00+08:00"
        el["最低溫度"].append({"t": t, "MinTemperature": str(10 + i)})
        el["最高溫度"].append({"t": t, "MaxTemperature": str(20 + i)})
        el["天氣現象"].append({"t": t, "Weather": "陰短暫雨"})
    return {n: el for _, ns in wc.REGIONS for n in ns}


def rain():
    return {d: [[float(i)] * len(rm.LONS) for _ in rm.LATS] for i, d in enumerate(DAYS)}


class TestRainMaps(unittest.TestCase):
    def test_fetch_batches_and_missing_day(self):
        calls = []

        def opener(url, timeout):
            n = url.split("latitude=")[1].split("&")[0].count(",") + 1
            calls.append(n)
            return io.BytesIO(json.dumps([{"daily": {"time": DAYS[:2], "precipitation_sum": [1.0, None]}}] * n).encode())
        out = rm.fetch_icon(opener)
        self.assertEqual(sum(calls), len(rm.LATS) * len(rm.LONS))
        self.assertLessEqual(max(calls), 100)
        self.assertEqual(list(out), DAYS[:1])

    def test_each_pill_uses_its_own_day(self):
        data = county()
        self.assertEqual(wc.region_cell(data, ["新竹縣"], [DAYS[4]])[:2], (14, 24))   # 週一 21
        self.assertEqual(wc.region_cell(data, ["新竹縣"], [DAYS[5]])[:2], (15, 25))   # 週二 22

    def test_render_cache_and_fallback(self):
        try:
            wc._font(20)
        except Exception:
            self.skipTest("缺 Pillow 或字型")

        def boom():
            raise RuntimeError("x")
        ok = (("測試", county),)
        with tempfile.TemporaryDirectory() as td:
            out, cache = os.path.join(td, "o"), os.path.join(td, "c")
            rm.run(out, cache, NOW, "", get_rain=rain, sources=ok)
            self.assertGreater(os.path.getsize(os.path.join(out, "raindays.jpg")), 10000)
            # 7 小時後抓失敗：沿用舊圖；超過 12 小時或隔天就不放
            for hours, kept in ((5, True), (13, False)):
                o = os.path.join(td, f"o{hours}")
                rm.run(o, cache, NOW + timedelta(hours=hours), "", get_rain=boom, sources=ok)
                self.assertEqual(os.path.exists(os.path.join(o, "raindays.jpg")), kept and hours < 6)
            empty = os.path.join(td, "e")
            rm.run(empty, os.path.join(td, "c2"), NOW, "", get_rain=boom, sources=ok)
            self.assertFalse(os.path.exists(os.path.join(empty, "raindays.json")))


if __name__ == "__main__":
    unittest.main()
