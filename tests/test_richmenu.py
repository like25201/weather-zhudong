"""P2-3：LINE rich menu／Flex Message（scripts/richmenu.py）。
純函式測試，不碰網路、不需要 token。"""
import json, os, subprocess, sys, unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import richmenu as rm

SCRIPT = os.path.join(os.path.dirname(__file__), "..", "scripts", "richmenu.py")


class RichMenuTest(unittest.TestCase):
    def test_three_buttons_match_bottom_bar(self):
        m = rm.build_rich_menu()
        rm.validate_rich_menu(m)
        self.assertEqual(m["size"], {"width": 2500, "height": 1686})
        self.assertEqual(m["name"], "竹東天氣")
        self.assertEqual(m["chatBarText"], "天氣看板")
        labels = [a["action"]["label"] for a in m["areas"]]
        self.assertEqual(labels, ["天氣看板", "聯繫秘書", "切換舊版"])
        # 三格等寬、鋪滿、不重疊
        self.assertEqual([a["bounds"]["x"] for a in m["areas"]], [0, 833, 1666])
        self.assertEqual(sum(a["bounds"]["width"] for a in m["areas"]), 2500)
        # 天氣看板開本站；另外兩個不憑空編 LINE 連結，用 message 動作
        self.assertEqual(m["areas"][0]["action"], {"type": "uri", "uri": rm.SITE_URL, "label": "天氣看板"})
        self.assertEqual(m["areas"][1]["action"]["type"], "message")
        self.assertEqual(m["areas"][2]["action"]["type"], "message")

    def test_custom_site_url(self):
        m = rm.build_rich_menu("https://example.invalid/")
        self.assertEqual(m["areas"][0]["action"]["uri"], "https://example.invalid/")

    def test_validation_rejects_bad(self):
        bad = rm.build_rich_menu()
        bad["size"] = {"width": 100, "height": 100}
        with self.assertRaises(ValueError):
            rm.validate_rich_menu(bad)
        bad = rm.build_rich_menu()
        bad["areas"][1]["bounds"]["x"] = 0   # 與第一格重疊
        with self.assertRaises(ValueError):
            rm.validate_rich_menu(bad)
        bad = rm.build_rich_menu()
        bad["areas"][0]["action"]["uri"] = "http://not-https.example/"
        with self.assertRaises(ValueError):
            rm.validate_rich_menu(bad)
        bad = rm.build_rich_menu()
        bad["areas"] = bad["areas"][:2]
        with self.assertRaises(ValueError):
            rm.validate_rich_menu(bad)


class FlexTest(unittest.TestCase):
    def test_flex_structure(self):
        msg = rm.build_flex_morning("2026-12-11（五）", rm.SAMPLE_REGIONS, rm.SITE_URL,
                                    image_url="https://example.invalid/m.jpg")
        rm.validate_flex(msg)
        self.assertEqual(msg["type"], "flex")
        self.assertIn("2026-12-11", msg["altText"])
        self.assertEqual(msg["contents"]["hero"]["url"], "https://example.invalid/m.jpg")
        body_text = json.dumps(msg, ensure_ascii=False)
        for name in ("北～苗", "中～雲", "嘉～屏", "基、宜", "花、東"):
            self.assertIn(name, body_text)
        self.assertIn(rm.SITE_URL, body_text)
        self.assertIn("開啟天氣看板", body_text)

    def test_missing_values_show_dash_not_crash(self):
        msg = rm.build_flex_morning("2026-12-11", [{"name": "北～苗", "lo": None, "hi": None,
                                                    "pops": [None, None, None]}])
        rm.validate_flex(msg)
        self.assertIn("–", json.dumps(msg, ensure_ascii=False))

    def test_empty_regions_rejected(self):
        with self.assertRaises(ValueError):
            rm.build_flex_morning("2026-12-11", [])
        bad = rm.build_flex_morning("2026-12-11", rm.SAMPLE_REGIONS)
        del bad["contents"]["footer"]
        with self.assertRaises(ValueError):
            rm.validate_flex(bad)


class CreateWithFakeOpener(unittest.TestCase):
    def test_create_posts_menu_uploads_image_sets_default(self):
        seen = []

        class Resp:
            def __init__(self, payload):
                self._p = payload
            def read(self):
                return self._p
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False

        def opener(req, timeout=30):
            seen.append(req)
            if req.full_url.endswith("/richmenu"):
                return Resp(b'{"richMenuId": "richmenu-123"}')
            return Resp(b"{}")

        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
            f.write(b"\x89PNG" + b"x" * 100)
            img = f.name
        try:
            menu_id = rm.create_rich_menu("DUMMY-TOKEN-FOR-TEST", rm.build_rich_menu(),
                                          image_path=img, set_default=True, opener=opener)
        finally:
            os.unlink(img)
        self.assertEqual(menu_id, "richmenu-123")
        self.assertEqual(len(seen), 3)   # 建立、上傳圖、設預設
        self.assertTrue(all(r.headers.get("Authorization") == "Bearer DUMMY-TOKEN-FOR-TEST" for r in seen))
        self.assertIn("/user/all/richmenu/richmenu-123", seen[-1].full_url)

    def test_create_without_token_env_is_cli_error_not_crash(self):
        r = subprocess.run([sys.executable, SCRIPT, "--create", "--image", "nope.png"],
                           capture_output=True, text=True,
                           env={k: v for k, v in os.environ.items()
                                if k != "LINE_CHANNEL_ACCESS_TOKEN"})
        self.assertEqual(r.returncode, 2)
        self.assertIn("LINE_CHANNEL_ACCESS_TOKEN", r.stderr)


class DryRunTest(unittest.TestCase):
    def test_dry_run_prints_valid_json_without_token(self):
        env = {k: v for k, v in os.environ.items() if k != "LINE_CHANNEL_ACCESS_TOKEN"}
        r = subprocess.run([sys.executable, SCRIPT, "--dry-run"], capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("天氣看板", r.stdout)
        self.assertIn("竹東天氣", r.stdout)
        # 兩個 JSON 區塊各自可解析
        menu_txt = r.stdout.split("=== rich_menu ===")[1].split("=== flex_morning")[0]
        flex_txt = r.stdout.split("=== flex_morning")[1].split("===", 1)[1]
        rm.validate_rich_menu(json.loads(menu_txt))
        rm.validate_flex(json.loads(flex_txt))
        self.assertNotIn("LINE_CHANNEL_ACCESS_TOKEN", r.stdout)


if __name__ == "__main__":
    unittest.main()
