"""2026-12-11「還沒完成或沒把握」五項的驗證測試：
06:27 漏報重播、外推分數累積、準確度 10 公里對照、轉涼決策留檔、通知決策日誌。"""
import io, json, os, sys, tempfile, unittest, urllib.error
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import accuracy, cooldown, fetch, morning, notify, nowcast, radar

TPE = timezone(timedelta(hours=8))
HOME = (24.736, 121.090)


def at(h, m=0, d=11):
    return datetime(2026, 12, d, h, m, tzinfo=TPE)


class Missed0627Replay(unittest.TestCase):
    """重播 2026-12-11：00:11 通知（38.7 dBZ，accuracy.json 實錄），
    之後條件每 20 分鐘斷斷續續達標（35 dBZ，未達變強門檻 43.7），
    06:27 下雨、07:11 回波 46.5 dBZ（accuracy.json 實錄的下一則通知）。"""

    def play(self):
        events = [(at(0, 11), 38.7, 2.4)]
        t = at(0, 31)
        while t <= at(7, 11):
            events.append((t, 46.5 if t == at(7, 11) else 35.0, 2.0))
            t += timedelta(minutes=20)
        out, state = [], None
        for when, dbz, mm in events:
            go, state = notify.decide(state, when, dbz, mm)
            if go:
                out.append((when, state["decision"]["reason"]))
                state = notify.sent(state, when)
        return out

    def test_remind_cap_prevents_six_hour_silence(self):
        out = self.play()
        times = [t for t, _ in out]
        # 舊邏輯只有 00:11 與 07:11（變強）；新邏輯 03:11、06:11 各重新提醒一次，
        # 06:27 的雨在 06:11 已被提醒涵蓋，07:11 變強照常通知。
        self.assertEqual(times, [at(0, 11), at(3, 11), at(6, 11), at(7, 11)])
        self.assertIn("重新提醒", out[1][1])
        self.assertIn("變強", out[3][1])

    def test_decision_reasons_recorded(self):
        go, s = notify.decide(None, at(0), 10, 0)
        self.assertEqual((go, s["decision"]["reason"]), (False, "未達門檻"))
        go, s = notify.decide(None, at(0), None, None)
        self.assertEqual(s["decision"]["reason"], "資料缺失，無法判斷")
        go, s = notify.decide(None, at(0), 40, 0)
        s = notify.sent(s, at(0))
        self.assertEqual(s["last_notify"], at(0).isoformat(timespec="seconds"))
        go, s = notify.decide(s, at(0, 20), 40, 0)
        self.assertFalse(go)
        self.assertIn("同一場雨已通知", s["decision"]["reason"])


class NotifyLog(unittest.TestCase):
    def test_run_notify_writes_decision_log(self):
        with tempfile.TemporaryDirectory() as d:
            state = os.path.join(d, "notify-state.json")
            log_path = os.path.join(d, "data", "notify-log.json")
            env = {"NTFY_TOPIC": "t"}
            sent = []
            orig = notify.send
            notify.send = lambda env, text, key, line=None: sent.append(text) or True
            try:
                radar.run_notify({"ok": True, "data": {"max_dbz": 40}},
                                 {"ok": True, "data": {"max_mm": 1.0}},
                                 state, env, at(0), log_path=log_path)
                radar.run_notify({"ok": True, "data": {"max_dbz": 40}},
                                 {"ok": True, "data": {"max_mm": 1.0}},
                                 state, env, at(0, 20), log_path=log_path)
            finally:
                notify.send = orig
            log = json.load(open(log_path, encoding="utf-8"))["log"]
            self.assertEqual(len(log), 2)
            self.assertEqual((log[0]["go"], log[0]["pushed"], log[0]["reason"]),
                             (True, True, "新的一場雨"))
            self.assertFalse(log[1]["go"])
            self.assertIn("同一場雨已通知", log[1]["reason"])
            self.assertEqual(len(sent), 1)


def frame(minutes, dbz_at_home=0):
    step = 0.025
    w = {"time": (at(0) + timedelta(minutes=minutes)).isoformat(), "step": step,
         "nx": 80, "ny": 80, "lat0": HOME[0] - 40 * step, "lon0": HOME[1] - 40 * step,
         "v": [[0] * 80 for _ in range(80)]}
    if dbz_at_home:
        for j in range(38, 43):
            for i in range(38, 43):
                w["v"][j][i] = dbz_at_home
    return w


class NowcastScore(unittest.TestCase):
    def result(self, minutes=0, dbz60=40, verify=True):
        r = {"time": (at(0) + timedelta(minutes=minutes)).isoformat(), "ok": True,
             "wet_at": 60, "acc1h": 1.0, "acc3h": 2.0,
             "series": [{"min": m, "dbz": dbz60 if m == 60 else 0, "mmh": 0}
                        for m in (0, 30, 60, 120, 180)]}
        if verify:
            r["verify"] = {"lead_min": 60, "time": r["time"], "csi20": 0.5, "persist20": 0.4,
                           "csi30": 0.25, "persist30": 0.2,
                           "counts20": {"hit": 5, "miss": 3, "fa": 2},
                           "pcounts20": {"hit": 4, "miss": 4, "fa": 2},
                           "counts30": {"hit": 1, "miss": 2, "fa": 1},
                           "pcounts30": {"hit": 1, "miss": 3, "fa": 1}}
        return r

    def test_verify_accumulates_and_dedupes(self):
        log = nowcast.update_score(None, self.result(0), [frame(0)], HOME, at(0))
        log = nowcast.update_score(log, self.result(0), [frame(0)], HOME, at(0))   # 同一輪重跑
        log = nowcast.update_score(log, self.result(10), [frame(10)], HOME, at(0, 10))
        s = nowcast.summarize_score(log)
        self.assertEqual(s["verify_n"], 2)
        self.assertEqual(s["csi20_counts"], {"hit": 10, "miss": 6, "fa": 4})
        self.assertEqual(s["csi20"], 0.5)
        self.assertGreater(s["csi20"], s["persist20"])

    def test_point_prediction_scored_against_later_frame(self):
        log = nowcast.update_score(None, self.result(0, dbz60=40), [frame(0)], HOME, at(0))
        # 60 分鐘後竹東真的有 40 dBZ 回波 → lead 60 hit；lead 30 預測乾、實況乾 → cn
        log = nowcast.update_score(log, None, [frame(30), frame(60, 40)], HOME, at(1))
        p = nowcast.summarize_score(log)["point"]
        self.assertEqual((p["60"]["hit"], p["60"]["pod"]), (1, 1.0))
        self.assertEqual(p["30"]["cn"], 1)

    def test_point_miss_and_false_alarm_and_expired(self):
        log = nowcast.update_score(None, self.result(0, dbz60=0), [frame(0)], HOME, at(0))
        log = nowcast.update_score(log, None, [frame(60, 40)], HOME, at(1))   # 預測乾、實際下 → miss
        self.assertEqual(nowcast.summarize_score(log)["point"]["60"]["miss"], 1)
        log = nowcast.update_score(None, self.result(0, dbz60=40), [frame(0)], HOME, at(0))
        log = nowcast.update_score(log, None, [frame(60, 0)], HOME, at(1))    # 預測下、實際乾 → fa
        p = nowcast.summarize_score(log)["point"]["60"]
        self.assertEqual((p["fa"], p["far"]), (1, 1.0))
        # 排程中斷：lead 到期後 60 分鐘仍無實況幀 → expired，不硬算
        log = nowcast.update_score(None, self.result(0), [frame(0)], HOME, at(0))
        log = nowcast.update_score(log, None, [frame(0)], HOME, at(5))
        self.assertEqual(nowcast.summarize_score(log)["point"]["180"]["expired"], 1)

    def test_load_score_site_404_and_error(self):
        missing = os.path.join(tempfile.mkdtemp(), "s.json")

        def boom(code):
            def f(url, timeout):
                raise urllib.error.HTTPError(url, code, "x", {}, io.BytesIO())
            return f
        self.assertIsNone(nowcast.load_score(missing, "https://x/", boom(404)))
        with self.assertRaises(urllib.error.HTTPError):
            nowcast.load_score(missing, "https://x/", boom(500))


class Accuracy10km(unittest.TestCase):
    def test_rain_nearby_but_not_home(self):
        t0 = at(12)
        smp = lambda m, wet: {"time": t0 + timedelta(minutes=m), "m10": wet, "h1": wet, "name": "竹東"}
        alert = {"key": "k", "dbz": 35, "mm": None, "pushed": True}
        # 5 公里內全乾、10 公里內 30 分鐘後有雨 → result=false、result10=hit
        log = accuracy.update(None, t0, alert, smp(0, False), smp(0, False))
        log = accuracy.update(log, t0 + timedelta(minutes=30), None, smp(30, False), smp(30, True))
        log = accuracy.update(log, t0 + timedelta(minutes=70), None, smp(70, False), smp(70, True))
        a = log["alerts"][0]
        self.assertEqual((a["result"], a["result10"]), ("false", "hit"))


class CooldownDecisionLog(unittest.TestCase):
    def test_decision_persisted_and_published(self):
        with tempfile.TemporaryDirectory() as d:
            out, st, mo = (os.path.join(d, n) for n in ("data", "c", "m"))
            os.makedirs(out); os.makedirs(mo)
            morning.dump(os.path.join(mo, "state.json"),
                         {"date": "2026-12-10",
                          "regs": [{"name": n, "lo": 18, "hi": 26} for n, _ in morning.REGIONS]})
            sys.path.insert(0, os.path.dirname(__file__))
            from test_cooldown import next_day
            # 明天最高 25（只降 1°）→ 不觸發，但決策要留檔
            path = os.path.join(mo, "state.json")
            morning.dump(path, {**morning.load(path), **next_day("2026-12-11", 25, 10)})
            self.assertFalse(cooldown.build(out, st, mo, at(18, d=10), "auto",
                                            draw=lambda p, *a: open(p, "wb").write(b"x")))
            cooldown.publish(out, st)
            cool = json.load(open(os.path.join(out, "cool.json"), encoding="utf-8"))
            self.assertEqual((cool["date"], cool["triggered"], cool["max_drop"], cool["drop_min"]),
                             ("2026-12-10", False, 1, 4))
            self.assertEqual(cool["rows"][0]["th"], 26)
            self.assertEqual(cool["rows"][0]["mh"], 25)


if __name__ == "__main__":
    unittest.main()
