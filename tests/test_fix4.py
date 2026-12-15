"""修正包4 測試：失敗告警只記錄不推播（Liu 2026-12-15 指示優先修擾民通知）。"""
import json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import health_alert


class AlertRecordOnly(unittest.TestCase):
    def setUp(self):
        self.sent = []
        self.orig = health_alert.notify.send
        health_alert.notify.send = lambda env, text, key: self.sent.append(text) or True

    def tearDown(self):
        health_alert.notify.send = self.orig

    def test_fail_default_no_push_but_recorded(self):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "alert-state.json")
            health_alert.main([path, "fail"], env={})          # 預設關閉推播
            health_alert.main([path, "fail"], env={"HEALTH_ALERT_PUSH": "0"})
            self.assertEqual(self.sent, [])                    # 不推 Liu 手機
            state = json.load(open(path))
            self.assertEqual(state["fail_count"], 2)           # 連續失敗計數照留
            self.assertIn("last_fail", state)
            self.assertIsNone(state["alerted_at"])             # 未推播不記節流
            self.assertEqual([h["mode"] for h in state["history"]], ["fail", "fail"])

    def test_recovery_recorded(self):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "alert-state.json")
            health_alert.main([path, "fail"], env={})
            health_alert.main([path, "ok"], env={})
            state = json.load(open(path))
            self.assertEqual(state["fail_count"], 0)
            self.assertIn("last_ok", state)
            self.assertIn("recovered_at", state)               # 恢復時間有記錄
            self.assertEqual([h["mode"] for h in state["history"]], ["ok", "fail"])
            self.assertEqual(self.sent, [])

    def test_push_switch_on_still_sends(self):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "alert-state.json")
            health_alert.main([path, "fail"], env={"HEALTH_ALERT_PUSH": "1"})
            self.assertEqual(len(self.sent), 1)                # 明確開啟才推
            self.assertIsNotNone(json.load(open(path))["alerted_at"])


if __name__ == "__main__":
    unittest.main()
