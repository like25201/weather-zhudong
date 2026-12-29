"""提前預警去重改用穩定鍵（瓜瓜 2026-12-29 09:11 裁決第 4 點）。

鍵＝目標日期 × 種類（lo/drop/cold/rain）× 嚴重程度，與文案無關：
- 舊文案的已推紀錄（只有全文）＋新文案 → 不重推。
- 新日期、新種類、升級 → 要推。
"""
import json, os, sys, tempfile, unittest
from datetime import date, datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import insights, morning

TPE = timezone(timedelta(hours=8))
NOW = datetime(2026, 12, 29, 5, 43, tzinfo=TPE)


def day(d, lo, hi, pop):
    return {"date": d, "lo": lo, "hi": hi, "pop": pop, "rh": 80, "wx": []}


def items_for(days, taipei=None):
    w = insights.early_warning(days, taipei=taipei)
    return w["items"] if w else []


class TestMarks(unittest.TestCase):
    def test_items_carry_marks(self):
        days = [day("2026-12-29", 15, 20, 10), day("2026-12-30", 12, 15, 80)]
        it = items_for(days, taipei={"2026-12-30": 11})[0]
        self.assertEqual(it["marks"], {"lo": 12, "drop": 5, "cold": 2, "rain": 80})

    def test_legacy_text_parsed(self):
        old = ("12/31 竹東一帶將有明顯變化（低溫約 13°、高溫降約 5°、台北低溫 11°（預報達強烈大陸冷氣團）、"
               "降雨機率升至 80%），請注意保暖，出門記得帶傘。")
        d, m = insights.warn_marks_from_text(old, date(2026, 12, 29))
        self.assertEqual(d, "2026-12-31")
        self.assertEqual(m, {"lo": 13, "drop": 5, "cold": 2, "rain": 80})

    def test_year_wrap(self):
        d, _ = insights.warn_marks_from_text("1/1 竹東一帶將有明顯變化（低溫約 12°），請注意保暖。",
                                             date(2026, 12, 30))
        self.assertEqual(d, "2027-01-01")
        d, _ = insights.warn_marks_from_text("12/31 竹東一帶將有明顯變化（低溫約 12°），請注意保暖。",
                                             date(2027, 1, 1))
        self.assertEqual(d, "2026-12-31")

    def test_unreadable_text(self):
        self.assertEqual(insights.warn_marks_from_text("亂寫一通", date(2026, 12, 29)), (None, {}))

    def test_old_dates_pruned(self):
        state = {"warning_sent_items": ["12/27 竹東一帶將有明顯變化（低溫約 12°），請注意保暖。"],
                 "warning_sent_marks": {"2026-12-28": {"lo": 11}, "2026-12-31": {"rain": 70}}}
        self.assertEqual(insights.warn_sent_marks(state, date(2026, 12, 29)),
                         {"2026-12-31": {"rain": 70}})


class TestFresh(unittest.TestCase):
    def test_rules(self):
        sent = {"2026-12-31": {"lo": 13, "drop": 5, "cold": 1, "rain": 70}}
        f = insights.warn_is_fresh
        self.assertFalse(f("2026-12-31", {"lo": 13, "rain": 70}, sent))      # 一樣
        self.assertFalse(f("2026-12-31", {"lo": 12}, sent))                  # 只低 1°，不算升級
        self.assertTrue(f("2026-12-31", {"lo": 11}, sent))                   # 低 2°，升級
        self.assertFalse(f("2026-12-31", {"lo": 15}, sent))                  # 變暖不推
        self.assertFalse(f("2026-12-31", {"drop": 7}, sent))                 # 多降 2°，不算
        self.assertTrue(f("2026-12-31", {"drop": 8}, sent))                  # 多降 3°，升級
        self.assertTrue(f("2026-12-31", {"cold": 2}, sent))                  # 冷氣團→強烈，升級
        self.assertFalse(f("2026-12-31", {"rain": 80}, sent))                # +10
        self.assertTrue(f("2026-12-31", {"rain": 90}, sent))                 # +20，升級
        self.assertTrue(f("2027-01-01", {"rain": 70}, sent))                 # 新日期
        sent2 = {"2026-12-31": {"rain": 70}}
        self.assertTrue(f("2026-12-31", {"rain": 70, "lo": 13}, sent2))      # 同日新種類

    def test_merge_keeps_worst(self):
        s = insights.warn_merge({"2026-12-31": {"lo": 11, "rain": 90}}, "2026-12-31", {"lo": 13, "rain": 70, "drop": 4})
        self.assertEqual(s, {"2026-12-31": {"lo": 11, "rain": 90, "drop": 4}})


class TestPush(unittest.TestCase):
    def _push(self, state):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "state.json")
            open(os.path.join(d, "img.jpg"), "wb").write(b"x")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(state, f, ensure_ascii=False)
            sent = []
            env = {"LINE_TOKEN": "t", "LINE_USER_ID": "u", "SITE_URL": "https://x"}
            with mock.patch.object(morning.notify, "send",
                                   lambda e, text, key: sent.append(text) or True):
                ok = morning.push(d, NOW, "auto", env, sender=lambda *a: True)
            with open(path, encoding="utf-8") as f:
                return ok, sent, json.load(f)

    def base(self, **kw):
        return {"date": "2026-12-29", "made": "2026-12-29T05:42:00+08:00",
                "mode": "auto", "layout": morning.LAYOUT, "sent": False, **kw}

    def days(self, lo31=13, pop31=80):
        return [day("2026-12-29", 15, 20, 30), day("2026-12-30", 16, 24, 20),
                day("2026-12-31", lo31, 18, pop31)]

    def test_old_wording_record_new_wording_not_repushed(self):
        # 合併前一天推過的舊文案（還寫「出門記得帶傘」），合併後新文案不寫帶傘：不重推
        old = "12/31 竹東一帶將有明顯變化（低溫約 13°、高溫降約 6°、降雨機率升至 80%），請注意保暖，出門記得帶傘。"
        new_items = items_for(self.days())
        self.assertNotIn("帶傘", new_items[0]["text"])
        self.assertNotEqual(new_items[0]["text"], old)
        ok, sent, st = self._push(self.base(warning_items=new_items, warning_sent_items=[old]))
        self.assertTrue(ok)
        self.assertEqual(sent, [])

    def test_old_wording_record_without_marks_in_items(self):
        # 舊 state 的 items 本身也沒有 marks（合併當天 state 檔是舊版產的）
        old = "12/31 竹東一帶將有明顯變化（降雨機率升至 80%），請出門記得帶傘。"
        new = {"date": "2026-12-31", "text": "12/31 竹東一帶將有明顯變化（降雨機率升至 80%）。"}
        ok, sent, _ = self._push(self.base(warning_items=[new], warning_sent_items=[old]))
        self.assertEqual(sent, [])

    def test_upgrade_pushed(self):
        old = "12/31 竹東一帶將有明顯變化（低溫約 13°、高溫降約 6°、降雨機率升至 80%），請注意保暖，出門記得帶傘。"
        items = items_for(self.days(lo31=10))           # 13° → 10°，低 3°
        ok, sent, st = self._push(self.base(warning_items=items, warning_sent_items=[old]))
        self.assertEqual(len(sent), 1)
        self.assertIn("低溫約 10°", sent[0])
        self.assertEqual(st["warning_sent_marks"]["2026-12-31"]["lo"], 10)

    def test_new_date_pushed_old_not(self):
        old = "12/30 竹東一帶將有明顯變化（低溫約 12°），請注意保暖。"
        days = [day("2026-12-29", 15, 20, 10), day("2026-12-30", 12, 20, 10),
                day("2026-12-31", 16, 21, 10), day("2027-01-01", 11, 17, 10)]
        items = items_for(days)
        self.assertEqual([i["date"] for i in items], ["2026-12-30", "2027-01-01"])
        ok, sent, st = self._push(self.base(warning_items=items, warning_sent_items=[old]))
        self.assertEqual(len(sent), 1)
        self.assertIn("1/1", sent[0])
        self.assertNotIn("12/30", sent[0])
        self.assertIn("2027-01-01", st["warning_sent_marks"])

    def test_second_run_same_marks_not_repushed(self):
        items = items_for(self.days())
        ok, sent, st = self._push(self.base(warning_items=items))
        self.assertEqual(len(sent), 1)
        # 隔天：文字變了（例如加了別的句子），鍵相同 → 不推
        changed = [{**items[0], "text": items[0]["text"].replace("。", "，雨下得久。")}]
        nxt = self.base(warning_items=changed, warning_sent_items=st["warning_sent_items"],
                        warning_sent_marks=st["warning_sent_marks"])
        ok, sent2, _ = self._push(nxt)
        self.assertEqual(sent2, [])


class TestNoUmbrellaAnywhere(unittest.TestCase):
    """全 repo 掃描：程式與網站的輸出文案不再有帶傘／帶雨具類提醒（12/29 09:11 裁決第 1、2 點）。"""
    PHRASES = ("帶傘", "帶雨具", "雨具備用", "記得帶", "帶把傘", "帶雨衣", "出門帶")

    def test_source_has_no_umbrella_strings(self):
        root = os.path.join(os.path.dirname(__file__), "..")
        hits = []
        for sub in ("scripts", "site", "cloudflare", "richmenu"):
            for dp, _, fs in os.walk(os.path.join(root, sub)):
                for fn in fs:
                    if not fn.endswith((".py", ".js", ".html", ".json")):
                        continue
                    p = os.path.join(dp, fn)
                    for n, line in enumerate(open(p, encoding="utf-8", errors="ignore"), 1):
                        code = line.split("#", 1)[0] if fn.endswith(".py") else line.split("//", 1)[0]
                        if any(ph in code for ph in self.PHRASES):
                            hits.append(f"{os.path.relpath(p, root)}:{n}: {line.strip()}")
        self.assertEqual(hits, [])


if __name__ == "__main__":
    unittest.main()


import shutil, subprocess

ADVICE_JS = r"""
const fs = require('fs');
const src = fs.readFileSync(process.argv[2], 'utf8');
eval(src.match(/function advice\([\s\S]*?\n\}/)[0] + ';globalThis.advice = advice');
console.log(JSON.stringify({
  high: advice([14, 18], [80, 60], [3], "15 時"),
  mid: advice([14, 18], [30], [3], ""),
  low: advice([14, 18], [20], [3], "9 時"),
}));
"""


@unittest.skipUnless(shutil.which("node"), "沒有 node")
class TestSiteAdviceNoUmbrella(unittest.TestCase):
    def test_advice_states_rain_facts_only(self):
        app = os.path.join(os.path.dirname(__file__), "..", "site", "app.js")
        with tempfile.TemporaryDirectory() as d:
            js = os.path.join(d, "t.js")
            open(js, "w").write(ADVICE_JS)
            out = json.loads(subprocess.run(["node", js, app], capture_output=True, text=True,
                                            check=True).stdout)
        self.assertIn("15 時起降雨機率 80%", out["high"]["tips"])
        self.assertIn("降雨機率 30%", out["mid"]["tips"])
        self.assertFalse(any("降雨" in t for t in out["low"]["tips"]))
        for v in out.values():
            for t in v["tips"]:
                self.assertNotIn("雨具", t)
                self.assertNotIn("傘", t)
