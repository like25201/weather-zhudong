import json, os, sys, tempfile, unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import nowcast as n

TPE = timezone(timedelta(hours=8))
T0 = datetime(2026, 12, 11, 6, 0, tzinfo=TPE)
HOME = (24.736, 121.090)
NX = NY = 80


def frame(minutes, blobs, v=40):
    """80x80 小格點，竹東在中央；blobs 是 [(i, j, 半徑格)]，其餘 0 dBZ。"""
    step = 0.025
    w = {"time": (T0 + timedelta(minutes=minutes)).isoformat(), "step": step, "nx": NX, "ny": NY,
         "lat0": HOME[0] - 40 * step, "lon0": HOME[1] - 40 * step, "v": [[0] * NX for _ in range(NY)]}
    for bi, bj, r in blobs:
        for j in range(NY):
            for i in range(NX):
                if (i - bi) ** 2 + (j - bj) ** 2 <= r * r:
                    w["v"][j][i] = v
    return w


class WindowTest(unittest.TestCase):
    def test_block_max_and_missing_as_zero(self):
        g = {"time": T0.isoformat(), "res": 0.0125, "nx": 400, "ny": 400, "lat0": 22.9, "lon0": 119.4,
             "v": [-999.0] * 160000}
        g["v"][int((23.0 - 22.9 + 0.0018) / 0.0125 + 1) * 400 + int((119.5 - 119.4 - 0.0081) / 0.0125 + 1)] = 33.0
        w = n.window(g, -0.0018, 0.0081)
        self.assertEqual((w["nx"], w["ny"]), (120, 120))
        flat = [x for r in w["v"] for x in r]
        self.assertEqual(max(flat), 33)
        self.assertEqual(min(flat), 0)


class MotionTest(unittest.TestCase):
    def test_recovers_known_shift(self):
        a = frame(-30, [(30, 36, 5)])
        b = frame(0, [(34, 38, 5)])               # 30 分鐘往東 4 格、往北 2 格
        m = n.estimate_motion(a, b, HOME)
        self.assertEqual((m["dx"], m["dy"]), (4, 2))
        self.assertGreater(m["conf"], 0.5)

    def test_no_echo_returns_none(self):
        self.assertIsNone(n.estimate_motion(frame(-30, []), frame(0, []), HOME))

    def test_stationary(self):
        m = n.estimate_motion(frame(-30, [(40, 40, 6)]), frame(0, [(40, 40, 6)]), HOME)
        self.assertEqual((m["dx"], m["dy"]), (0, 0))


class ForecastTest(unittest.TestCase):
    def test_upwind_blob_arrives_at_expected_time(self):
        a, b = frame(-30, [(26, 40, 4)]), frame(0, [(30, 40, 4)])    # 每 30 分鐘東移 4 格
        m = n.estimate_motion(a, b, HOME)
        f = n.forecast(b, m, HOME)
        # 竹東在 i=40，雲中心 i=30，半徑 4：中心距 10 格，邊緣距 6 格，約 45 分鐘（4 格/30 分）後邊緣進入 2 格取樣圈
        self.assertIsNotNone(f["wet_at"])
        self.assertTrue(30 <= f["wet_at"] <= 60, f["wet_at"])
        self.assertGreater(f["acc3h"], 0)
        self.assertAlmostEqual(f["motion"]["speed_kmh"], 4 * 2.52 * 2, delta=1.5)

    def test_moving_away_means_no_rain(self):
        a, b = frame(-30, [(40, 30, 4)]), frame(0, [(36, 30, 4)])     # 往西移，離竹東越來越遠
        m = n.estimate_motion(a, b, HOME)
        f = n.forecast(b, m, HOME)
        self.assertIsNone(f["wet_at"])
        self.assertEqual(f["acc3h"], 0)

    def test_rain_rate_monotonic(self):
        self.assertEqual(n.dbz_to_mmh(5), 0)
        self.assertLess(n.dbz_to_mmh(20), n.dbz_to_mmh(30))
        self.assertAlmostEqual(n.dbz_to_mmh(30), 2.7, delta=0.2)
        self.assertLessEqual(n.dbz_to_mmh(90), 100)


class VerifyTest(unittest.TestCase):
    def test_perfect_translation_beats_persistence(self):
        frames = [frame(m, [(40 + m // 15 * 2, 40, 5)]) for m in range(-90, 1, 10)]   # 每 15 分鐘東移 2 格
        r = n.verify(frames, HOME)
        self.assertEqual(r["lead_min"], 60)
        self.assertGreater(r["csi20"], 0.8)
        self.assertGreater(r["csi20"], r["persist20"])

    def test_too_few_frames(self):
        self.assertIsNone(n.verify([frame(0, [])], HOME))


class RunTest(unittest.TestCase):
    def test_state_and_output(self):
        with tempfile.TemporaryDirectory() as d:
            state, out = os.path.join(d, "s.json"), os.path.join(d, "o.json")
            g = lambda m: {"time": (T0 + timedelta(minutes=m)).isoformat(), "res": 0.0125, "nx": 200, "ny": 200,
                           "lat0": 24.0, "lon0": 120.5, "v": [0.0] * 40000}
            for m in range(-40, 1, 10):               # 先灌歷史幀（全空）
                n.run(g(m), 0, 0, state, out, HOME)
            r = json.load(open(out, encoding="utf-8"))
            self.assertFalse(r["ok"])                 # 沒回波不外推
            self.assertEqual(len(n.load_frames(state)), 5)
            for m in range(-120, 1, 10):              # 超過 KEEP 要裁掉
                n.run(g(m), 0, 0, state, out, HOME)
            self.assertLessEqual(len(n.load_frames(state)), n.KEEP)


if __name__ == "__main__":
    unittest.main()
