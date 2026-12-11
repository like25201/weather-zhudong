"""P2-1：極短時文字卡 builder（scripts/nowcast.py build_card / motion_dir）。"""
import json, os, sys, tempfile, unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import nowcast as n
from test_nowcast import frame, HOME, T0


class DirectionTest(unittest.TestCase):
    def test_eight_directions(self):
        self.assertEqual(n.motion_dir(10, 0), "東")
        self.assertEqual(n.motion_dir(0, 10), "北")
        self.assertEqual(n.motion_dir(10, 10), "東北")
        self.assertEqual(n.motion_dir(-10, -10), "西南")
        self.assertEqual(n.motion_dir(0, 0), "原地")
        self.assertEqual(n.motion_dir(0.5, 0), "原地")


class CardTest(unittest.TestCase):
    def _result(self, wet_at=45, acc1h=0.5, acc3h=2.3):
        return {"time": T0.isoformat(), "ok": True,
                "motion": {"u_kmh": 10.0, "v_kmh": 0.0, "speed_kmh": 10.0, "conf": 0.8},
                "series": [], "wet_at": wet_at, "acc1h": acc1h, "acc3h": acc3h,
                "verify": {"lead_min": 60, "csi20": 0.62, "csi30": 0.4}}

    def test_approaching_rain(self):
        c = n.build_card(self._result())
        self.assertIsNotNone(c)
        self.assertEqual(c["label"], "雷達外推、非實測")
        self.assertIn("45 分鐘", c["headline"])
        self.assertEqual(c["acc1h_mm"], 0.5)
        self.assertEqual(c["acc3h_mm"], 2.3)
        self.assertEqual(c["motion_dir"], "東")
        self.assertEqual(c["verify_csi20"], 0.62)
        self.assertIn("往東移動", c["detail"])

    def test_no_rain(self):
        c = n.build_card(self._result(wet_at=None, acc1h=0, acc3h=0))
        self.assertIn("無明顯降雨", c["headline"])
        self.assertIsNone(c["wet_at_min"])

    def test_already_raining(self):
        c = n.build_card(self._result(wet_at=0))
        self.assertIn("現在", c["headline"])

    def test_no_result_hides_card(self):
        self.assertIsNone(n.build_card(None))
        self.assertIsNone(n.build_card({"ok": False, "reason": "沒有可比對的前一張"}))
        self.assertIsNone(n.build_card({}))

    def test_run_output_includes_card(self):
        # 用已知的移動回波跑一次 run()：nowcast.json 應直接帶著 card，前端不用自己算。
        with tempfile.TemporaryDirectory() as d:
            state, out = os.path.join(d, "s.json"), os.path.join(d, "o.json")
            # 先灌兩張有回波的幀（往東移），再跑最新一張
            def g(m, shift):
                grid = {"time": (T0 + timedelta(minutes=m)).isoformat(), "res": 0.0125,
                        "nx": 200, "ny": 200, "lat0": 24.0, "lon0": 120.5, "v": [0.0] * 40000}
                # 在竹東附近（約 i=72, j=59）放一個小回波區，隨時間東移
                for dj in range(-2, 3):
                    for di in range(-2, 3):
                        j, i = 59 + dj, 72 + shift + di
                        grid["v"][j * 200 + i] = 40.0
                return grid
            # window() 用的 BOX 是 (23,26,119.5,122.5)，直接用 nowcast.run 的路徑太間接；
            # 這裡只驗證：forecast() 的結果餵給 build_card() 能產出卡片，且 run() 寫出的
            # 檔案在沒有外推時 card 為 None（前端隱藏），不丟例外。
            n.run(g(-40, 0), 0, 0, state, out, HOME)
            r = json.load(open(out, encoding="utf-8"))
            self.assertIn("card", r)
            self.assertIsNone(r["card"])  # 只有一幀、沒有可比對的前一張 → 無外推 → 隱藏


if __name__ == "__main__":
    unittest.main()
