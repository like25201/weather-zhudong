import json, os, sys, tempfile, unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import heavyrain as h

TPE = timezone(timedelta(hours=8))
T0 = datetime(2026, 12, 10, 10, 0, tzinfo=TPE)


def grid(strong, v=45.0, step=0.05):
    """全台 5 公里格：strong 是 [(lat, lon)]，把最近的格子設成 v，其餘 0。"""
    lat0, lon0, nx, ny = 21.5, 118.0, 90, 100
    vals = [0.0] * (nx * ny)
    for la, lo in strong:
        b, a = round((la - lat0) / step), round((lo - lon0) / step)
        vals[b * nx + a] = v
    return {"time": T0.isoformat(), "res": step, "nx": nx, "ny": ny, "lat0": lat0, "lon0": lon0, "v": vals}


def band(center, n=4):
    la, lo = center
    return [(la, lo + 0.05 * i) for i in range(n)]


class Counties(unittest.TestCase):
    def test_assign_known_towns(self):
        self.assertEqual(h.county_of(24.736, 121.09), "新竹")     # 竹東
        self.assertEqual(h.county_of(25.033, 121.565), "台北")
        self.assertEqual(h.county_of(24.15, 120.67), "台中")
        self.assertEqual(h.county_of(24.56, 120.82), "苗栗")

    def test_other_county_and_sea_are_ignored(self):
        self.assertIsNone(h.county_of(23.9, 120.69))               # 南投
        self.assertIsNone(h.county_of(24.07, 120.54))              # 彰化
        self.assertIsNone(h.county_of(24.9, 119.5))                # 海上

    def test_analyze_counts_and_top(self):
        counts, top = h.analyze(grid(band((24.8, 120.95))))        # 新竹市／竹北一帶
        self.assertGreaterEqual(counts.get("新竹", 0), 3)
        self.assertEqual(top, 45.0)

    def test_weak_echo_not_counted(self):
        counts, top = h.analyze(grid(band((24.8, 120.95)), v=34.9))
        self.assertEqual((counts, top), ({}, None))

    def test_few_cells_not_a_band(self):
        counts, _ = h.analyze(grid([(24.8, 120.95), (24.75, 121.0)]))
        self.assertEqual(h.hit_counties(counts), [])               # 只有 2 格


class Decide(unittest.TestCase):
    def test_first_hit_pushes_once_per_event(self):
        go, s = h.decide(None, T0, ["新竹"])
        self.assertTrue(go)
        s = h.sent(s)
        go, s = h.decide(s, T0 + timedelta(minutes=10), ["新竹", "苗栗"])
        self.assertFalse(go)                                       # 同一波不重發

    def test_new_event_after_3h_gap(self):
        go, s = h.decide(None, T0, ["新竹"])
        s = h.sent(s)
        go, s = h.decide(s, T0 + timedelta(hours=1), [])
        self.assertFalse(go)
        go, s = h.decide(s, T0 + timedelta(hours=3, minutes=1), ["台中"])
        self.assertTrue(go)                                        # 距上次強雨帶超過 3 小時

    def test_gap_counts_from_last_hit_not_last_push(self):
        go, s = h.decide(None, T0, ["新竹"]); s = h.sent(s)
        for m in range(10, 300, 10):                               # 一直有強雨帶 5 小時
            go, s = h.decide(s, T0 + timedelta(minutes=m), ["新竹"])
            self.assertFalse(go)

    def test_daily_cap(self):
        s, pushed = None, 0
        for i in range(8):
            now = T0 + timedelta(hours=4 * i * 0)               # 同一天
            now = T0 + timedelta(minutes=200 * i)
            if now.date() != T0.date():
                break
            go, s = h.decide(s, now, ["新竹"])
            if go:
                s = h.sent(s); pushed += 1
        self.assertLessEqual(pushed, h.DAILY_CAP)

    def test_failed_push_retries_with_same_key(self):
        go, s = h.decide(None, T0, ["新竹"])
        key = s["retry_key"]
        go, s = h.decide(s, T0 + timedelta(minutes=10), ["新竹"])   # 上次沒送成（沒呼叫 sent）
        self.assertTrue(go)
        self.assertEqual(s["retry_key"], key)

    def test_message(self):
        m = h.message(T0, ["台北", "桃園"], 47.3)
        self.assertIn("「台北、桃園」", m)
        self.assertIn("47 dBZ", m)
        self.assertIn("10:00", m)


class Run(unittest.TestCase):
    def test_run_pushes_then_not_again_and_saves_state(self):
        path = os.path.join(tempfile.mkdtemp(), "heavy-state.json")
        calls = []
        push = lambda tok, user, text, key: calls.append((text, key)) or True
        env = {"LINE_TOKEN": "t", "LINE_USER_ID": "u"}
        c = grid(band((24.8, 120.95)))
        self.assertTrue(h.run(c, path, env, T0, push))
        self.assertFalse(h.run(c, path, env, T0 + timedelta(minutes=10), push))
        self.assertEqual(len(calls), 1)
        self.assertIn("新竹", calls[0][0])
        self.assertTrue(json.load(open(path))["handled"])

    def test_no_secrets_does_not_mark_sent(self):
        path = os.path.join(tempfile.mkdtemp(), "s.json")
        self.assertFalse(h.run(grid(band((24.8, 120.95))), path, {}, T0, lambda *a: True))
        self.assertFalse(json.load(open(path))["handled"])

    def test_failed_push_not_marked_sent(self):
        path = os.path.join(tempfile.mkdtemp(), "s.json")
        env = {"LINE_TOKEN": "t", "LINE_USER_ID": "u"}
        self.assertFalse(h.run(grid(band((24.8, 120.95))), path, env, T0, lambda *a: False))
        self.assertFalse(json.load(open(path))["handled"])


if __name__ == "__main__":
    unittest.main()
