import json, os, sys, tempfile, unittest
from datetime import datetime, timedelta
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import fetch, radar

NOW = datetime(2026, 12, 8, 21, 0, tzinfo=fetch.TPE)
T = "2026-12-08T20:50:00+08:00"


def grid(value=0.0, spot=None, xml=False):
    lon0, lat0, res, nx, ny = 117.975, 19.975, 0.0125, 441, 561
    v = [value] * (nx * ny)
    if spot:
        lat, lon, x = spot
        v[round((lat + 0.0018 - lat0) / res) * nx + round((lon - 0.0081 - lon0) / res)] = x
    body = ",".join(f"{a:.3E}" for a in v)
    p = {"StartPointLongitude": "117.975", "StartPointLatitude": "19.975", "GridResolution": "0.0125",
         "DateTime": T, "GridDimensionX": "441", "GridDimensionY": "561"}
    if xml:
        return "<d>" + "".join(f"<{k}>{x}</{k}>" for k, x in p.items()) + f"<contents><content>{body}</content></contents></d>"
    return json.dumps({"dataset": {"datasetInfo": {"parameterSet": p}, "contents": {"contentDescription": "說明", "content": body}}}, ensure_ascii=False)


class R(unittest.TestCase):
    def test_position_json_and_xml(self):
        for xml in (False, True):
            q = radar.qpf_section(grid(spot=(24.736, 121.090, 7.5), xml=xml), NOW)
            self.assertEqual((q["town_mm"], q["max_mm"]), (7.5, 7.5))
            self.assertLess(fetch.km(fetch.HOME, q["cells"][0][:2]), 1)

    def test_radius(self):
        near = radar.qpf_section(grid(spot=(24.736 + 0.07, 121.090, 9)), NOW)    # 約 8 km
        far = radar.qpf_section(grid(spot=(24.736 + 0.12, 121.090, 9)), NOW)     # 約 13 km
        self.assertEqual((near["town_mm"], near["max_mm"], far["max_mm"]), (0, 9, 0))

    def test_missing_and_stale_are_not_dry(self):
        self.assertFalse(fetch.section(lambda: radar.qpf_section(grid(-999), NOW))["ok"])
        self.assertFalse(fetch.section(lambda: radar.radar_section(grid(), NOW + timedelta(hours=1)))["ok"])
        self.assertFalse(fetch.section(lambda: radar.radar_section("{}", NOW))["ok"])

    def test_radar_no_observation_is_not_dry(self):
        self.assertFalse(fetch.section(lambda: radar.radar_section(grid(-999), NOW))["ok"])
        self.assertEqual(radar.radar_section(grid(-99), NOW)["max_dbz"], 0.0)
        self.assertEqual(radar.radar_section(grid(-999, spot=(24.736, 121.090, 35)), NOW)["max_dbz"], 35)

    def test_diag_counts_raw_values(self):
        d = {}
        self.assertTrue(fetch.section(lambda: radar.qpf_section(grid(-99), NOW, d))["ok"])
        self.assertGreater(d["qpf"]["area"]["m99"], 100)
        self.assertEqual(d["qpf"]["area"]["zero"], 0)

    def test_qpf_minus99_is_dry(self):
        q = radar.qpf_section(grid(-99), NOW)
        self.assertEqual((q["town_mm"], q["max_mm"], q["cells"]), (0, 0, []))
        q = radar.qpf_section(grid(-99, spot=(24.736, 121.090, 6)), NOW)
        self.assertEqual((q["town_mm"], q["max_mm"]), (6, 6))

    def test_coarse_grid(self):
        c = radar.coarse_section(grid(-99, spot=(24.75, 121.75, 12)), NOW)
        self.assertEqual((c["nx"], c["ny"], c["res"], len(c["v"])), (90, 100, 0.05, 9000))
        self.assertEqual(max(c["v"]), 12)
        i = c["v"].index(12)
        self.assertLess(fetch.km((24.75, 121.75), (c["lat0"] + i // c["nx"] * c["res"], c["lon0"] + i % c["nx"] * c["res"])), 4.5)
        self.assertEqual(sum(1 for v in c["v"] if v == 0), 8999)      # -99 當作沒有

    def test_coarse_missing_is_null_not_dry(self):
        self.assertFalse(fetch.section(lambda: radar.coarse_section(grid(-999), NOW))["ok"])
        self.assertFalse(fetch.section(lambda: radar.coarse_section(grid(), NOW + timedelta(hours=1)))["ok"])
        with self.assertRaises(ValueError):      # 只有一格有值、其餘缺值：整份不可用，不能當沒雨
            radar.coarse_section(grid(-999, spot=(24.736, 121.090, 35)), NOW)

    def test_coarse_radar_allows_mostly_missing(self):
        g = grid(-999, spot=(24.736, 121.090, 35))
        c = radar.coarse_section(g, NOW, strict=False)       # 雷達：只有一格有值也可用，其餘為 null
        self.assertEqual(max(v for v in c["v"] if v is not None), 35)
        self.assertGreater(sum(1 for v in c["v"] if v is None), 8000)
        with self.assertRaises(ValueError):
            radar.coarse_section(grid(-999), NOW, strict=False)

    def test_notify_flow(self):
        wet = {"ok": True, "data": {"max_dbz": 45}}
        bad = {"ok": False, "data": None}
        sent = []
        push = lambda *a: sent.append(a) or True
        env = {"LINE_TOKEN": "t", "LINE_USER_ID": "u"}
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.json")
            radar.run_notify(wet, bad, p, {}, NOW, push)        # 沒設 secrets
            self.assertEqual(sent, [])
            radar.run_notify(wet, bad, p, env, NOW, push)
            radar.run_notify(wet, bad, p, env, NOW + timedelta(minutes=10), push)
            self.assertEqual(len(sent), 1)

    def test_phases_notify_once_then_rest_reads_result(self):
        class FakeDT(datetime):
            @classmethod
            def now(cls, tz=None):
                return NOW
        sent = []
        saved = (radar.datetime, radar.file_text, radar.notify.send, dict(os.environ))
        radar.datetime = FakeDT
        radar.file_text = lambda dataset, key, *a: grid(5.0, spot=(fetch.HOME[0], fetch.HOME[1], 45.0)) if dataset in ("O-A0059-001", "F-B0046-001") else "{}"
        radar.notify.send = lambda env, text, key, line=None, ntfy=None: sent.append(text) or True
        os.environ.update({"CWA_API_KEY": "k", "NTFY_TOPIC": "t"})
        os.environ.pop("SITE_URL", None)
        try:
            with tempfile.TemporaryDirectory() as d:
                out, st = os.path.join(d, "data"), os.path.join(d, "notify-state.json")
                radar.main(out, st, "notify")
                self.assertEqual(len(sent), 1)
                self.assertFalse(os.path.exists(os.path.join(out, "rain.json")))   # notify 階段不寫其餘資料
                alert = json.load(open(os.path.join(d, "notify-alert.json"), encoding="utf-8"))
                self.assertTrue(alert["pushed"])
                radar.main(out, st, "rest")
                self.assertEqual(len(sent), 1)                                     # 不會重複通知
                self.assertTrue(os.path.exists(os.path.join(out, "rain.json")))
        finally:
            radar.datetime, radar.file_text, radar.notify.send = saved[:3]
            os.environ.clear()
            os.environ.update(saved[3])

    def test_file_text_retries_once(self):
        calls = []
        def fake(url, timeout=90):
            calls.append(timeout)
            if len(calls) == 1:
                raise RuntimeError("下載失敗 timeout")
            return b"ok"
        saved = radar.download
        radar.download = fake
        try:
            self.assertEqual(radar.file_text("X", "k", 30, 2), "ok")
            self.assertEqual(calls, [30, 30])
            calls.clear()
            with self.assertRaises(RuntimeError):
                radar.file_text("X", "k")                       # 預設只試一次
            self.assertEqual(calls, [90])
        finally:
            radar.download = saved

    def test_frames(self):
        meta = json.dumps({"parameterSet": {"LongitudeRange": "118.0-124.0", "LatitudeRange": "20.5-26.5"},
                           "ProductURL": "https://x/a.png", "DateTime": T})
        old = [("2026-12-08T20:40:00+08:00", lambda: b"\x89PNGold"), ("2026-12-08T10:00:00+08:00", lambda: b"\x89PNG")]
        with tempfile.TemporaryDirectory() as d:
            out = radar.frame_section(meta, d, old, get=lambda u: b"\x89PNGnew")
            self.assertEqual(out["bounds"], [[20.5, 118.0], [26.5, 124.0]])
            self.assertEqual([f["time"][11:16] for f in out["frames"]], ["20:40", "20:50"])


if __name__ == "__main__":
    unittest.main()
