"""修正包5測試：提前預警多筆並列、逐筆去重。"""
import json, os, sys, tempfile, unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import insights, morning

TPE = timezone(timedelta(hours=8))


def day(date, lo, hi, pop):
    return {"date": date, "lo": lo, "hi": hi, "pop": pop, "rh": 80, "wx": []}


class TestMultiWarning(unittest.TestCase):
    def test_1216_scenario_lists_both(self):
        # 2026-12-16 實測情境：12/17 低溫13°、12/19 降雨機率80% 同時達門檻，
        # 舊版只顯示最早一筆遮住降雨；多筆並列兩筆都要在。
        days = [day("2026-12-16", 15, 25, 10), day("2026-12-17", 13, 24, 20),
                day("2026-12-18", 16, 24, 40), day("2026-12-19", 16, 22, 80)]
        warn = insights.early_warning(days)
        self.assertIsNotNone(warn)
        self.assertEqual([it["date"] for it in warn["items"]],
                         ["2026-12-17", "2026-12-19"])
        self.assertIn("12/17", warn["text"])
        self.assertIn("低溫約 13°", warn["text"])
        self.assertIn("12/19", warn["text"])
        self.assertIn("降雨機率升至 80%", warn["text"])
        self.assertIn("低溫約 13°", warn["text"])
        self.assertNotIn("帶傘", warn["text"])
        self.assertIn("降雨機率升至", warn["text"])

    def test_same_day_merged_one_item(self):
        # 同一天低溫＋降雨合併一筆，不重複列
        days = [day("2026-12-17", 16, 24, 20), day("2026-12-18", 13, 19, 80)]
        warn = insights.early_warning(days)
        self.assertEqual(len(warn["items"]), 1)
        self.assertIn("低溫約 13°", warn["items"][0]["text"])
        self.assertNotIn("帶傘", warn["items"][0]["text"])
        self.assertIn("降雨機率升至", warn["items"][0]["text"])

    def test_outside_window_not_listed(self):
        # 第4天（12/20 低溫12°）窗口外不列
        days = [day("2026-12-16", 15, 25, 10), day("2026-12-17", 16, 24, 10),
                day("2026-12-18", 16, 24, 10), day("2026-12-19", 16, 24, 10),
                day("2026-12-20", 12, 16, 10)]
        self.assertIsNone(insights.early_warning(days))


class TestPerItemDedup(unittest.TestCase):
    def _push(self, state):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "state.json")
            open(os.path.join(d, "img.jpg"), "wb").write(b"x")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(state, f, ensure_ascii=False)
            sent = []
            env = {"LINE_TOKEN": "t", "LINE_USER_ID": "u", "SITE_URL": "https://x"}
            now = datetime(2026, 12, 16, 5, 43, tzinfo=TPE)
            with mock.patch.object(morning.notify, "send",
                                   lambda e, text, key: sent.append(text) or True):
                ok = morning.push(d, now, "auto", env,
                                  sender=lambda *a: True)
            with open(path, encoding="utf-8") as f:
                new_state = json.load(f)
            return ok, sent, new_state

    def base_state(self, **kw):
        return {"date": "2026-12-16", "made": "2026-12-16T05:42:00+08:00",
                "mode": "auto", "layout": morning.LAYOUT, "sent": False, **kw}

    def test_only_fresh_items_pushed(self):
        old = "12/17 竹東一帶將有明顯變化（低溫約 15°），請注意保暖。"
        new = "12/19 竹東一帶將有明顯變化（降雨機率升至 80%），請出門記得帶傘。"
        state = self.base_state(
            warning_items=[{"date": "2026-12-17", "text": old},
                           {"date": "2026-12-19", "text": new}],
            warning_sent_items=[old])
        ok, sent, new_state = self._push(state)
        self.assertTrue(ok)
        self.assertEqual(len(sent), 1)
        self.assertIn("12/19", sent[0])
        self.assertNotIn("12/17", sent[0])
        self.assertEqual(new_state["warning_sent_items"], [old, new])

    def test_all_sent_no_push(self):
        item = "12/17 竹東一帶將有明顯變化（低溫約 15°），請注意保暖。"
        state = self.base_state(
            warning_items=[{"date": "2026-12-17", "text": item}],
            warning_sent_items=[item])
        ok, sent, _ = self._push(state)
        self.assertTrue(ok)
        self.assertEqual(sent, [])


if __name__ == "__main__":
    unittest.main()
