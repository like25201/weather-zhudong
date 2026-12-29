"""晚報改圖（任務 20261226-02）：產圖、部署後傳送、各種失敗退回文字版。"""
import io, json, os, sys, tempfile, unittest, urllib.error
from datetime import timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import coldalert, evening, eveningcard, morning
from test_alerts import ENV, NOW, county_records, forecast, info, records

SITE = "https://example.test/w/"


def get(dataset, key):
    return records(info()) if dataset == coldalert.DATASET else county_records()


def fake_draw(card, stamp):
    class Img:
        def save(self, path, *a, **k):
            open(path, "wb").write(b"x")
    fake_draw.card = card
    return Img()


def has_fonts():
    try:
        morning.font(20, "Bold"), morning.font(20, "Regular")
        return True
    except Exception:
        return False


class EveningCard(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.data, self.cards = os.path.join(t.name, "data"), os.path.join(t.name, "cards")
        self.state, self.pending = os.path.join(t.name, "s.json"), os.path.join(t.name, "p.json")
        os.makedirs(self.data)
        morning.dump(os.path.join(self.data, "forecast.json"), forecast())
        self.env = {**ENV, "SITE_URL": SITE, "DEPLOYED": "true"}
        self.texts, self.images = [], []

    def build(self, now=NOW, draw=fake_draw, mode="auto"):
        return evening.build(self.data, self.state, self.cards, self.pending, {**self.env, "EVENING_MODE": mode},
                             now, get=get, draw=draw)

    def send(self, now=NOW, ready=lambda url: True, card_ok=True, text_ok=True, env=None, mode="auto"):
        def text(token, user, body, key):
            self.texts.append((body, key))
            return text_ok

        def card(token, user, url, preview, body, key):
            self.images.append((url, preview, body, key))
            return card_ok
        return evening.send_pending(self.data, self.state, self.pending,
                                    {**self.env, **(env or {}), "EVENING_MODE": mode}, now,
                                    get=get, send=text, send_card=card, ready=ready)

    def test_card_then_no_second_send(self):
        self.assertTrue(self.build())
        self.assertTrue(self.send())
        url, preview, body, _ = self.images[0]
        self.assertTrue(url.startswith(SITE + "data/evening-20261224-"))
        self.assertTrue(os.path.exists(os.path.join(self.data, url.rsplit("/", 1)[1])))
        self.assertTrue(os.path.exists(os.path.join(self.data, preview.rsplit("/", 1)[1])))   # 假圖沒縮圖，沿用原圖
        self.assertIn("晚報 12/25 竹東 14–22°", body)
        self.assertNotIn("\n", body)
        self.assertEqual(self.texts, [])
        self.assertTrue(morning.load(self.state)["sent"])
        os.remove(self.pending)
        self.assertFalse(self.build(now=NOW + timedelta(minutes=10)))
        self.assertFalse(self.send(now=NOW + timedelta(minutes=10)))
        self.assertEqual(len(self.images), 1)

    def test_card_fields_match_text(self):
        self.build()
        text = morning.load(self.pending)["text"]
        card = fake_draw.card
        for value in (card["temp"], card["diff"], card["trend"], card["alert"]["until"]):
            if value is None:          # 測試資料沒有台北預報
                self.assertIsNone(card["taipei"])
                continue
            self.assertIn(value, text)
        for name, pop in card["pops"]:
            self.assertIn(f"{name} {pop}", text)
        for r in card["regions"]:
            self.assertIn(f"{r['name']}：{r['temp']}", text)
            self.assertIn(r["word"], text)

    def assert_text_only(self):
        self.assertEqual(len(self.texts), 1)
        self.assertIn("天氣晚報｜明天 12/25 竹東", self.texts[0][0])

    def test_draw_failure_sends_text(self):
        def boom(*a):
            raise OSError("no font")
        self.assertTrue(self.build(draw=boom))
        self.assertTrue(self.send())
        self.assertEqual(self.images, [])
        self.assert_text_only()

    def test_deploy_failure_sends_text_without_waiting(self):
        self.build()
        def never(url):
            self.fail("部署失敗不該等圖片")
        self.assertTrue(self.send(ready=never, env={"DEPLOYED": "false"}))
        self.assert_text_only()

    def test_image_not_ready_sends_text(self):
        self.build()
        self.assertTrue(self.send(ready=lambda url: False))
        self.assertEqual(self.images, [])
        self.assert_text_only()

    def test_card_send_failure_sends_text_with_same_key(self):
        self.build()
        self.assertTrue(self.send(card_ok=False))
        self.assert_text_only()
        self.assertEqual(self.texts[0][1], self.images[0][3])

    def test_both_fail_counts_one_try(self):
        self.build()
        self.assertFalse(self.send(card_ok=False, text_ok=False))
        self.assertEqual(morning.load(self.state)["tries"], 1)

    def test_no_pending_falls_back_to_text(self):
        self.assertTrue(self.send())
        self.assert_text_only()

    def test_deploy_past_window_still_sends(self):
        self.build(now=NOW.replace(hour=20, minute=59))
        self.assertTrue(self.send(now=NOW.replace(hour=21, minute=4)))
        self.assertEqual(len(self.images), 1)

    def test_outside_window_and_preview_never_send(self):
        self.assertFalse(self.build(now=NOW.replace(hour=12)))
        self.assertFalse(self.send(now=NOW.replace(hour=12)))
        self.assertFalse(self.build(mode="preview"))
        self.assertFalse(self.send(mode="preview"))
        self.assertEqual(self.texts + self.images, [])
        self.assertFalse(os.path.exists(self.cards))

    def test_old_cards_republished_and_trimmed(self):
        os.makedirs(self.cards)
        for i in range(10):
            for suffix in (".jpg", "-preview.jpg"):
                open(os.path.join(self.cards, f"evening-202612{i:02d}-190000{suffix}"), "wb").write(b"x")
        self.build(now=NOW.replace(hour=12))
        self.assertEqual(len(os.listdir(self.cards)), evening.KEEP * 2)      # 每張含縮圖
        self.assertEqual(sorted(f for f in os.listdir(self.data) if f.startswith("evening-")), sorted(os.listdir(self.cards)))

    def test_image_wait_is_bounded(self):
        clock, calls = [0], []

        def opener(req, timeout):
            calls.append(req.full_url)
            raise urllib.error.URLError("404")

        def sleep(sec):
            clock[0] += sec
        self.assertFalse(evening.image_ready("https://x/y.jpg", opener=opener, sleep=sleep, clock_=lambda: clock[0]))
        self.assertLessEqual(clock[0], evening.IMAGE_WAIT)
        self.assertGreater(len(calls), 1)

    def test_push_card_request(self):
        seen = {}

        class R(io.BytesIO):
            status = 200

        def opener(req, timeout):
            seen.update(json.loads(req.data), key=req.get_header("X-line-retry-key"))
            return R()
        self.assertTrue(evening.push_card("t", "u", "https://x/a.jpg", "https://x/a-preview.jpg", "摘要", "k", opener=opener))
        self.assertEqual([m["type"] for m in seen["messages"]], ["image", "text"])
        self.assertEqual(seen["key"], "k")

    def test_quiet_day_hides_alert_and_cold(self):
        card = {}
        self.assertIsNone(evening.cold_line({"2026-12-25": 18}, "2026-12-25", card))
        self.assertIsNone(evening.alert_line("k", NOW, lambda *a: records(), card))
        out = evening.summary({**card, "day": "2026-12-25", "verdict": {"head": "陰天為主，雨機率不高"}})   # 28-01 摘要帶主標
        self.assertNotIn("特報", out)
        self.assertIn("不定級", evening.cold_line({}, "2026-12-25"))

    def test_lasting_wording(self):
        self.assertEqual(eveningcard.lasting_lines("竹東自 12月26日 18 時起已約 25 小時在 13° 以下、預計到 12月28日 9 時、整段約 63 小時"),
                         ["竹東 13° 以下自 12月26日 18 時起已約 25 小時", "預計到 12月28日 9 時，整段約 63 小時"])
        self.assertIn("至少", "".join(eveningcard.lasting_lines("竹東自 12月25日 16 時起連續至少約 30 小時在 13° 以下（預報只看到 12月26日 22 時）")))

    def test_workflow_order(self):
        with open(os.path.join(os.path.dirname(__file__), "..", ".github", "workflows", "update.yml"), encoding="utf-8") as f:
            wf = f.read()
        self.assertLess(wf.find("evening.py build"), wf.find("actions/deploy-pages"))
        self.assertGreater(wf.find("evening.py send"), wf.rfind("actions/deploy-pages"))
        step = wf[wf.find("name: 天氣晚報傳 LINE"):wf.find("evening.py send")]
        self.assertIn("if: always()", step)

    @unittest.skipUnless(has_fonts(), "沒有中文字型")
    def test_real_draw(self):
        self.assertTrue(self.build(draw=eveningcard.draw))
        image = morning.load(self.pending)["image"]
        from PIL import Image
        with Image.open(os.path.join(self.cards, image["name"])) as m:
            self.assertEqual(m.width, 1080)
        self.assertLess(os.path.getsize(os.path.join(self.cards, image["preview"])), 1_000_000)


if __name__ == "__main__":
    unittest.main()
