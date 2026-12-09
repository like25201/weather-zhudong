import io, os, sys, tempfile, unittest, urllib.error
from datetime import datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import accuracy, fetch  # noqa: E402

T0 = datetime(2026, 12, 8, 12, 0, tzinfo=fetch.TPE)
M = lambda n: T0 + timedelta(minutes=n)
S = lambda n, m10=False, h1=False: {"time": M(n), "m10": m10, "h1": h1, "name": "竹東"}
A = {"key": "k1", "dbz": 35, "mm": None, "pushed": True}


def play(steps):
    log = None
    for minute, alert, smp in steps:
        log = accuracy.update(log, M(minute), alert, smp)
    return log


class Accuracy(unittest.TestCase):
    def test_hit_and_not_a_miss(self):
        log = play([(0, A, S(-5)), (10, A, S(5)), (40, None, S(35, True, True))])
        self.assertEqual(([a["result"] for a in log["alerts"]], log["misses"]), (["hit"], []))

    def test_false_alarm(self):
        log = play([(0, A, S(0)), (30, None, S(30)), (65, None, S(60))])
        self.assertEqual(log["alerts"][0]["result"], "false")

    def test_already_raining(self):
        self.assertEqual(play([(0, A, S(-5, True, True))])["alerts"][0]["result"], "raining")

    def test_unknown_when_gap(self):
        self.assertEqual(play([(0, A, S(0)), (130, None, S(125))])["alerts"][0]["result"], "unknown")
        self.assertEqual(play([(0, A, None), (200, None, None)])["alerts"][0]["result"], "unknown")

    def test_no_guessing_at_window_edges(self):
        # 通知在第 3 分，每 10 分一筆觀測
        run = lambda t0, wet_at: play([(0, None, S(0))] + [(t0, A, None)] + [
            (n, None, S(n, n in wet_at, any(n - 60 < w <= n for w in wet_at))) for n in range(10, 91, 10)])
        self.assertEqual(run(3, {70})["alerts"][0]["result"], "unknown")   # 雨可能在 60~63 分或之後
        self.assertEqual(run(3, {80})["alerts"][0]["result"], "false")
        self.assertEqual(run(3, {10})["alerts"][0]["result"], "unknown")   # 雨可能在通知前
        self.assertEqual(run(3, {30})["alerts"][0]["result"], "hit")

    def test_half_hour_schedule(self):
        log = play([(0, A, S(0)), (30, None, S(30, False, True))])
        self.assertEqual(log["alerts"][0]["result"], "hit")
        log = play([(0, A, S(0)), (30, None, S(30)), (60, None, S(60))])
        self.assertEqual(log["alerts"][0]["result"], "false")

    def test_miss_counted_once(self):
        log = play([(0, None, S(0)), (10, None, S(10, True, True)), (20, None, S(20, True, True)),
                    (60, None, S(60, False, True)), (90, None, S(90)), (120, None, S(120, True, True))])
        self.assertEqual(len(log["misses"]), 1)        # 第二陣距上次下雨未滿 2 小時，算同一場
        for n in (180, 230):
            log = accuracy.update(log, M(n), None, S(n))
        log = accuracy.update(log, M(250), None, S(250, True, True))
        self.assertEqual(len(log["misses"]), 2)

    def test_hit_is_never_also_a_miss(self):
        log = play([(0, None, S(0)), (203, None, S(200)), (203, A, None), (220, None, S(210, True, True))])
        self.assertEqual(log["misses"], [])

    def test_first_ever_sample_wet_is_not_miss(self):
        self.assertEqual(play([(0, None, S(0, True, True))])["misses"], [])

    def test_sample_any_station_within_5km(self):
        st = lambda km, m10, h1=0.0, name=None: {"km": km, "time": T0.isoformat(), "m10": m10, "h1": h1, "name": name or str(km)}
        # 9 公里外的站不算；5 公里內任一站有雨就算有雨
        obs = {"rain": {"data": [st(9, "T"), st(2, 0.0), st(4, 0.5)]}}
        s = accuracy.sample(obs)
        self.assertEqual((s["m10"], s["h1"], s["name"], s["names"]), (True, False, "4", "2、4"))
        # 全部有資料且都沒雨 → 乾
        obs = {"rain": {"data": [st(2, 0.0), st(4, 0.0)]}}
        s = accuracy.sample(obs)
        self.assertEqual((s["m10"], s["h1"]), (False, False))
        # 有站缺值又沒看到雨 → 不能確定沒雨
        obs = {"rain": {"data": [st(2, 0.0), st(4, None)]}}
        self.assertIsNone(accuracy.sample(obs))
        # 有站缺值但另一站 10 分鐘內有雨 → 仍算有雨
        obs = {"rain": {"data": [st(2, 0.5, 1.0), st(4, None)]}}
        self.assertTrue(accuracy.sample(obs)["m10"])
        # 有站缺值、另一站只有 1 小時內有雨 → 無法確定 10 分鐘內，當沒資料
        obs = {"rain": {"data": [st(2, 0.0, 1.0), st(4, None)]}}
        self.assertIsNone(accuracy.sample(obs))
        # 5 公里內沒有站、或資料壞掉
        self.assertIsNone(accuracy.sample({"rain": {"data": [st(9, 0.0)]}}))
        self.assertIsNone(accuracy.sample({"rain": {"ok": False, "data": None}}))

    def test_site_error_does_not_reset(self):
        def boom(code):
            def f(url, timeout):
                raise urllib.error.HTTPError(url, code, "x", {}, io.BytesIO())
            return f
        missing = os.path.join(tempfile.mkdtemp(), "a.json")
        self.assertIsNone(accuracy.load(missing, "https://x/", boom(404)))
        with self.assertRaises(urllib.error.HTTPError):
            accuracy.load(missing, "https://x/", boom(500))


if __name__ == "__main__":
    unittest.main()
