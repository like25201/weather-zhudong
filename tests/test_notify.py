import os, sys, unittest, urllib.error
from datetime import datetime, timedelta, timezone
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import notify

T0 = datetime(2026, 12, 8, 8, 0, tzinfo=timezone(timedelta(hours=8)))
h = lambda n: T0 + timedelta(hours=n)


def run(events, state=None):
    """events: [(時間, dbz, mm)] → 實際推播的時間清單"""
    out = []
    for t, dbz, mm in events:
        go, state = notify.decide(state, t, dbz, mm)
        if go:
            out.append(t)
            state = notify.sent(state)
    return out, state


class T(unittest.TestCase):
    def test_threshold(self):
        self.assertEqual(run([(h(0), 29.9, 2.9)])[0], [])
        self.assertEqual(run([(h(0), 30, None)])[0], [h(0)])
        self.assertEqual(run([(h(0), None, 3.0)])[0], [h(0)])
        self.assertEqual(run([(h(0), None, None)])[0], [])

    def test_forecast_needs_radar_echo(self):
        self.assertEqual(run([(h(0), 0, 3.0)])[0], [])        # 14:31 誤報：只有預報雨量、雷達沒回波
        self.assertEqual(run([(h(0), 14.9, 5.0)])[0], [])
        self.assertEqual(run([(h(0), 15, 3.0)])[0], [h(0)])   # 預報達標＋雷達有回波才通知
        self.assertEqual(run([(h(0), 20, 2.9)])[0], [])

    def test_one_per_rain_event(self):
        ev = [(h(i / 6), 40, None) for i in range(30)]       # 連下 5 小時
        self.assertEqual(run(ev)[0], [h(0)])

    def test_dry_reset(self):
        self.assertEqual(run([(h(0), 40, 0), (h(1.9), 40, 0)])[0], [h(0)])
        self.assertEqual(run([(h(0), 40, 0), (h(1), 0, 0), (h(2), 40, 0)])[0], [h(0), h(2)])

    def test_daily_cap_and_next_day(self):
        ev = [(h(i * 2), 40, 0) for i in range(8)]           # 08:00 起每 2 小時一場
        out, state = run(ev)
        self.assertEqual(len(out), 6)
        self.assertEqual(run([(h(15), 40, 0)], state)[0], [])        # 同一場跨日前後不補發
        self.assertEqual(run([(h(18), 40, 0)], state)[0], [h(18)])   # 隔天新的一場

    def test_failed_push_retries(self):
        go, s = notify.decide(None, h(0), 40, 0)
        self.assertTrue(go)
        go2, _ = notify.decide(s, h(0.2), 40, 0)             # 沒呼叫 sent()
        self.assertTrue(go2)
        self.assertEqual(s["count"], 0)

    def test_retry_key_and_409(self):
        _, a = notify.decide(None, h(0), 40, 0)
        _, b = notify.decide(a, h(0.2), 40, 0)
        _, c = notify.decide(notify.sent(b), h(3), 40, 0)
        self.assertEqual(a["retry_key"], b["retry_key"])
        self.assertNotEqual(b["retry_key"], c["retry_key"])

        def fail(code):
            def opener(req, timeout):
                self.assertEqual(req.get_header("X-line-retry-key"), "k")
                raise urllib.error.HTTPError(req.full_url, code, "", {}, None)
            return opener

        self.assertTrue(notify.push("t", "u", "x", "k", fail(409)))
        self.assertFalse(notify.push("t", "u", "x", "k", fail(429)))

    def test_send_test(self):
        got = []
        notify.send_test({"LINE_TOKEN": "t", "LINE_USER_ID": "u"}, lambda *a: got.append(a) or True)
        self.assertEqual(len(got), 1)
        with self.assertRaises(SystemExit):
            notify.send_test({}, lambda *a: True)


if __name__ == "__main__":
    unittest.main()
