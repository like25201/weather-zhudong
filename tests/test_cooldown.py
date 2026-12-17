import os, sys, tempfile, unittest
from datetime import datetime
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import fetch, morning, cooldown

at = lambda h, m=0, d=10: datetime(2026, 12, d, h, m, tzinfo=fetch.TPE)
ENV = {"LINE_TOKEN": "t", "LINE_USER_ID": "u", "SITE_URL": "https://x.invalid/"}


def records(day, hi, pop):
    def el(name, key, vals, k="DataTime"):
        return {"ElementName": name, "Time": [{k: f"{day}T{h:02d}:00:00+08:00", "ElementValue": [{key: v}]} for h, v in vals]}
    locs = [{"LocationName": c, "WeatherElement": [
        el("溫度", "Temperature", [(6, "18"), (12, str(hi))]),
        el("3小時降雨機率", "ProbabilityOfPrecipitation", [(6, str(pop)), (12, "10"), (18, "-")], "StartTime"),
        el("天氣現象", "Weather", [(6, "陰")], "StartTime")]} for _, cs in morning.REGIONS for c in cs]
    return {"Locations": [{"Location": locs}]}


class Cool(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.out, self.st, self.mo = (os.path.join(t.name, n) for n in ("data", "c", "m"))
        os.makedirs(self.out)
        os.makedirs(self.mo)

    def today(self, hi=26, day="2026-12-10"):
        morning.dump(os.path.join(self.mo, "state.json"),
                     {"date": day, "regs": [{"name": n, "lo": 18, "hi": hi} for n, _ in morning.REGIONS]})

    def build(self, now, mode="auto", hi=20, pop=10):
        return cooldown.build(self.out, self.st, self.mo, now, mode, "k",
                              get_records=lambda: records(f"{now.date() + __import__('datetime').timedelta(days=1)}", hi, pop),
                              draw=lambda p, *a: open(p, "wb").write(b"x"))

    def send(self, now, mode="auto", ok=True):
        return cooldown.push(self.st, now, mode, ENV, sender=lambda *a: ok)

    def test_drop_threshold(self):
        row = lambda hi: {"name": "北～苗", "lo": 18, "hi": hi}
        reg = lambda hi, pops=(10, None, None): {"name": "北～苗", "lo": 17, "hi": hi, "pops": list(pops), "wx": []}
        self.assertTrue(cooldown.analyze([row(26)], [reg(22)])["triggered"])
        self.assertFalse(cooldown.analyze([row(26)], [reg(23)])["triggered"])

    def test_rain_tag_at_50(self):
        row = {"name": "北～苗", "lo": 18, "hi": 26}
        reg = lambda p: {"name": "北～苗", "lo": 17, "hi": 22, "pops": [p, 10, None], "wx": []}
        self.assertEqual(cooldown.analyze([row], [reg(50)])["rain"], ["北～苗"])
        self.assertEqual(cooldown.analyze([row], [reg(49)])["rain"], [])

    def test_missing_today_is_none(self):
        res = cooldown.analyze([], [{"name": "北～苗", "lo": 17, "hi": 22, "pops": [None] * 3, "wx": []}])
        self.assertIsNone(res["max_drop"])
        self.assertFalse(res["triggered"])

    def test_window_and_no_today(self):
        self.today()
        self.assertFalse(self.build(at(12)))
        self.assertFalse(self.build(at(22)))
        os.remove(os.path.join(self.mo, "state.json"))
        self.assertFalse(self.build(at(18)))

    def test_not_triggered_decides_once(self):
        self.today(hi=26)
        self.assertFalse(self.build(at(18), hi=25))
        self.assertFalse(cooldown.need(morning.load(os.path.join(self.st, "state.json")), at(19), "auto"))

    def test_trigger_send_once_and_retry(self):
        self.today(hi=26)
        self.assertTrue(self.build(at(18), hi=20))
        self.assertFalse(self.send(at(18, 2), ok=False))
        self.assertTrue(self.send(at(18, 12)))
        self.assertFalse(self.send(at(18, 22)))
        self.assertFalse(self.build(at(19), hi=20))

    def test_preview_builds_but_never_sends(self):
        self.today(hi=26)
        self.assertTrue(self.build(at(12), mode="preview", hi=25))
        self.assertFalse(self.send(at(12), mode="preview"))

    def test_publish_keeps_recent(self):
        h = os.path.join(self.st, "hist")
        os.makedirs(h)
        for i in range(5):
            open(os.path.join(h, f"cool-2026121{i}-1800.jpg"), "wb").write(b"x")
        cooldown.publish(self.out, self.st)
        self.assertEqual(len([f for f in os.listdir(self.out) if f.startswith("cool-")]), cooldown.KEEP)

    def test_render_smoke(self):
        try:
            import PIL  # noqa
        except Exception:  # 半安裝的 Pillow 也算沒有
            self.skipTest("no pillow")
        # 字型也是環境依賴：#475 的教訓——測試步驟時字型未必已裝，
        # 缺字型就跳過，不要硬失敗。render() 只用 Regular/Bold
        # （正式環境的 fonts-noto-cjk 只有這兩種），任一缺失（例如 apt 裝到一半逾時）都要跳過。
        missing = [w for w in ("Regular", "Bold")
                   if not os.path.exists(
                       f"/usr/share/fonts/opentype/noto/NotoSansCJK-{w}.ttc")]
        if missing:
            self.skipTest(f"沒有 Noto CJK 字型：{', '.join(missing)}")
        row = [{"name": n, "lo": 18, "hi": 26} for n, _ in morning.REGIONS]
        reg = [{"name": n, "lo": 16, "hi": 21, "pops": [60, 20, None], "wx": ["陰"]} for n, _ in morning.REGIONS]
        p = os.path.join(self.out, "x.jpg")
        cooldown.render(p, cooldown.analyze(row, reg), "note", at(18))
        self.assertLess(os.path.getsize(p), 1_000_000)


class BaselineTest(unittest.TestCase):
    """下午部署重建早報，不得覆蓋早上的今天高低溫。"""

    def test_afternoon_rebuild_keeps_morning_values(self):
        regs = lambda hi: [{"name": "竹、苗", "lo": 18, "hi": hi, "pops": []}]
        early = morning.baseline(None, at(6), regs(26))
        late = morning.baseline(early, at(17), regs(20))
        self.assertEqual(late["regs"][0]["hi"], 26)
        self.assertEqual(morning.baseline(late, at(22), regs(19))["regs"][0]["hi"], 26)

    def test_no_morning_values_means_empty(self):
        regs = [{"name": "竹、苗", "lo": 18, "hi": 20}]
        self.assertEqual(morning.baseline(None, at(17), regs)["regs"], [])
        stale = {"regs_date": "2000-01-01", "regs": regs}
        self.assertEqual(morning.baseline(stale, at(17), regs)["regs"], [])
        # 舊版狀態沒有 regs_date（今天 17:05 那份就是），不沿用
        self.assertEqual(morning.baseline({"date": "x", "regs": regs}, at(17), regs)["regs"], [])


if __name__ == "__main__":
    unittest.main()
