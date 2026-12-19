import json, os, sys, unittest, urllib.error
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
        self.assertEqual(run([(h(0), 24.9, 1.9)])[0], [])          # 2026-12-20 門檻降一級：25 dBZ／2 mm
        self.assertEqual(run([(h(0), 25, None)])[0], [h(0)])
        self.assertEqual(run([(h(0), None, 2.0)])[0], [h(0)])
        self.assertEqual(run([(h(0), None, None)])[0], [])

    def test_forecast_needs_radar_echo(self):
        self.assertEqual(run([(h(0), 0, 3.0)])[0], [])        # 14:31 誤報：只有預報雨量、雷達沒回波
        self.assertEqual(run([(h(0), 9.9, 5.0)])[0], [])
        self.assertEqual(run([(h(0), 10, 2.0)])[0], [h(0)])   # 預報達標＋雷達有回波才通知
        self.assertEqual(run([(h(0), 20, 1.9)])[0], [])

    def test_strong_forecast_bypasses_radar(self):
        # 12/19 13:17：預報 9.2 mm、雷達 0 dBZ，舊規則被擋到 13:31；強預報（>=6 mm）不需雷達確認
        self.assertEqual(run([(h(0), 0, 9.2)])[0], [h(0)])
        self.assertEqual(run([(h(0), 0, 5.9)])[0], [])
        self.assertEqual(run([(h(0), 0, 6.0)])[0], [h(0)])

    def test_wide_radius_radar(self):
        def go(dbz, mm, wide):
            g, st = notify.decide(None, T0, dbz, mm, wide)
            return g, st["decision"]
        g, d = go(10, 0, 30)                # 近處沒雨、20 公里內已有 30 dBZ：提前通知
        self.assertTrue(g); self.assertTrue(d["wide_wet"]); self.assertFalse(d["old_wet"])
        self.assertFalse(go(10, 0, 29.9)[0])
        self.assertFalse(go(10, 0, None)[0])    # 舊呼叫方式（沒有外圍值）行為不變
        self.assertIn("20 公里內", notify.message(T0, 10, 0, False, 31))
        self.assertIn("10 公里內", notify.message(T0, 26, 0, False, 31))

    def test_log_marks_old_rule(self):
        _, st = notify.decide(None, T0, 26.5, 0.4)
        d = st["decision"]
        self.assertEqual((d["wet"], d["old_wet"], d["rule"]), (True, False, notify.RULE))
        _, st = notify.decide(None, T0, 44, 0)
        self.assertEqual((st["decision"]["wet"], st["decision"]["old_wet"]), (True, True))
        self.assertTrue(notify.old_rule_wet(None, 3.0)); self.assertFalse(notify.old_rule_wet(0, 9.2))

    def test_one_per_rain_event(self):
        # 連下 5 小時：同一場雨只通知一次，但壓制上限 3 小時，滿 3 小時重新提醒一次
        # （2026-12-11 06:27 漏報教訓，見 notify.REMIND_AFTER）
        ev = [(h(i / 6), 40, None) for i in range(30)]
        self.assertEqual(run(ev)[0], [h(0), h(3)])

    def test_dry_reset(self):
        m = lambda n: T0 + timedelta(minutes=n)
        # 雨停不到 30 分又下 → 還是同一場；停超過 30 分再下 → 新的一場再通知
        self.assertEqual(run([(m(0), 40, 0), (m(10), 0, 0), (m(25), 40, 0)])[0], [m(0)])
        self.assertEqual(run([(m(0), 40, 0), (m(10), 40, 0), (m(20), 0, 0), (m(50), 0, 0), (m(60), 40, 0)])[0], [m(0), m(60)])
        self.assertEqual(run([(h(0), 40, 0), (h(1), 0, 0), (h(2), 40, 0)])[0], [h(0), h(2)])

    def test_escalation(self):
        m = lambda n: T0 + timedelta(minutes=n)
        out, st = run([(m(0), 32, 0), (m(10), 36.9, 0), (m(20), 37, 0), (m(30), 41.9, 0), (m(40), 42, 0)])
        self.assertEqual(out, [m(0), m(20), m(40)])   # 32→37 剛好升 5 通知；37→41.9 不夠；42 才夠
        self.assertEqual(st["level"], 42)

    def test_escalation_chain_and_message(self):
        m = lambda n: T0 + timedelta(minutes=n)
        out, st = run([(m(0), 31, 0), (m(10), 40, 0), (m(20), 48, 0), (m(30), 40, 0)])
        self.assertEqual(out, [m(0), m(10), m(20)])
        go, s = notify.decide(None, m(0), 31, 0)
        self.assertFalse(s["escalate"])
        s = notify.sent(s)
        go, s = notify.decide(s, m(10), 40, 0)
        self.assertTrue(go and s["escalate"])
        self.assertTrue(notify.message(m(10), 40, 0, True).startswith("雨勢變強"))
        self.assertTrue(notify.message(m(0), 31, 0).startswith("快下雨了"))

    def test_escalation_failed_push_retries_and_cap(self):
        m = lambda n: T0 + timedelta(minutes=n)
        _, s = notify.decide(None, m(0), 31, 0)
        s = notify.sent(s)
        go, s = notify.decide(s, m(10), 40, 0)
        k = s["retry_key"]
        go2, s2 = notify.decide(s, m(20), 40, 0)      # 沒呼叫 sent()：重試、同一把 key
        self.assertTrue(go2)
        self.assertEqual(s2["retry_key"], k)
        s3 = {**notify.sent(s2), "count": notify.DAILY_CAP}
        self.assertFalse(notify.decide(s3, m(30), 60, 0)[0])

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


class NtfyTests(unittest.TestCase):
    def test_push_ntfy_sends_json_with_title_and_click(self):
        seen = {}

        class R:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *a): return False

        def opener(req, timeout):
            seen["body"] = json.loads(req.data.decode("utf-8"))
            seen["url"] = req.full_url
            return R()
        self.assertTrue(notify.push_ntfy("secret-topic", "標題 ⚠️\n內文第一行\n第二行", click="https://x/", opener=opener))
        self.assertEqual(seen["url"], "https://ntfy.sh/")
        self.assertEqual(seen["body"], {"topic": "secret-topic", "title": "標題 ⚠️", "message": "內文第一行\n第二行", "click": "https://x/"})

    def test_push_ntfy_failure_does_not_print_topic(self):
        import io, contextlib
        def opener(req, timeout):
            raise urllib.error.HTTPError(req.full_url, 429, "x", {}, io.BytesIO())
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertFalse(notify.push_ntfy("secret-topic", "a\nb", opener=opener))
        self.assertNotIn("secret-topic", buf.getvalue())
        self.assertIn("429", buf.getvalue())

    def test_send_prefers_ntfy_and_skips_line(self):
        calls = []
        env = {"NTFY_TOPIC": "t", "LINE_TOKEN": "k", "LINE_USER_ID": "u"}
        ok = notify.send(env, "x\ny", "key", line=lambda *a: calls.append("line") or True,
                         ntfy=lambda *a, **k: calls.append("ntfy") or True)
        self.assertTrue(ok)
        self.assertEqual(calls, ["ntfy"])

    def test_send_falls_back_to_line_when_ntfy_fails(self):
        calls = []
        env = {"NTFY_TOPIC": "t", "LINE_TOKEN": "k", "LINE_USER_ID": "u"}
        ok = notify.send(env, "x\ny", "key", line=lambda *a: calls.append("line") or True,
                         ntfy=lambda *a, **k: calls.append("ntfy") or False)
        self.assertTrue(ok)
        self.assertEqual(calls, ["ntfy", "line"])

    def test_send_without_ntfy_uses_line_as_before(self):
        calls = []
        ok = notify.send({"LINE_TOKEN": "k", "LINE_USER_ID": "u"}, "x", "key",
                         line=lambda *a: calls.append("line") or True, ntfy=lambda *a, **k: calls.append("ntfy") or True)
        self.assertTrue(ok)
        self.assertEqual(calls, ["line"])

    def test_send_ntfy_fails_and_no_line_returns_false(self):
        self.assertFalse(notify.send({"NTFY_TOPIC": "t"}, "x", "key", ntfy=lambda *a, **k: False))
        self.assertFalse(notify.send({}, "x", "key"))

    def test_can_send(self):
        self.assertTrue(notify.can_send({"NTFY_TOPIC": "t"}))
        self.assertTrue(notify.can_send({"LINE_TOKEN": "k", "LINE_USER_ID": "u"}))
        self.assertFalse(notify.can_send({"LINE_TOKEN": "k"}))
