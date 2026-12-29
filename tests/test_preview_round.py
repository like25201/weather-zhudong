"""預覽輪護欄：證明不推播、不部署、不動 main。"""
import os, sys, unittest, urllib.request

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import morning, notify, preview_round


class Guard(unittest.TestCase):
    def setUp(self):
        self.real = urllib.request.OpenerDirector.open
        self.sent = []
        self.inner = preview_round._open
        preview_round._open = lambda opener, req, *a, **k: self.sent.append(req)
        self.env = {name: "x" for name in preview_round.SECRETS}
        preview_round.lock_down(self.env)

    def tearDown(self):
        urllib.request.OpenerDirector.open = self.real
        preview_round._open = self.inner

    def test_secrets_removed(self):
        self.assertEqual(self.env, {})

    def test_every_push_path_is_blocked(self):
        self.assertFalse(notify.push("t", "u", "hi", "k"))
        self.assertFalse(morning.push_image("t", "u", "https://x/a.jpg", "k"))
        try:
            notify.push_ntfy("topic", "hi")
        except Exception:
            pass
        for req in (urllib.request.Request("https://example.com/", method="POST", data=b"x"),
                    "https://api.line.me/v2/bot/info", "https://ntfy.sh/topic"):
            with self.assertRaises(RuntimeError):
                urllib.request.urlopen(req)
        self.assertEqual(self.sent, [])

    def test_plain_get_still_works(self):
        urllib.request.urlopen("https://opendata.cwa.gov.tw/x")
        self.assertEqual(len(self.sent), 1)


class Workflow(unittest.TestCase):
    def test_preview_workflow_removed(self):
        # 瓜瓜 12/29 15:11 裁決：preview.yml 合併前刪掉；main 上不得有任何 workflow 推到 claude/ 分支
        wf = os.path.join(ROOT, ".github", "workflows")
        self.assertFalse(os.path.exists(os.path.join(wf, "preview.yml")))
        for name in os.listdir(wf):
            with open(os.path.join(wf, name), encoding="utf-8") as f:
                self.assertNotIn("claude/exciting-bardeen", f.read(), name)


if __name__ == "__main__":
    unittest.main()
