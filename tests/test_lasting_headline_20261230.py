"""瓜瓜 2026-12-30 07:45 裁決：低溫持續段不含明天時不搶晚報主標，只進依據行並寫起點；
含明天時維持原主標。早報：持續段不佔結論行第一行。資料全是假的。"""
import os, sys, unittest
from datetime import datetime, timedelta
from unittest import mock

sys.path.insert(0, os.path.dirname(__file__))
from evening_states import NOW, state          # NOW＝12/28 19:10，明天＝12/29
import fetch, insights, morning


def temps(start, end, first=datetime(2026, 12, 27, 0), last=datetime(2027, 1, 2, 0)):
    """start～end（含，"MM-DD HH"）是 12°，其餘 16°；每小時一點。"""
    at = lambda s: datetime.strptime(("2027-" if s.startswith("01") else "2026-") + s, "%Y-%m-%d %H")
    a, b, t, out = at(start), at(end), first, []
    while t <= last:
        out.append((t.isoformat() + "+08:00", 12 if a <= t <= b else 16))
        t += timedelta(hours=1)
    return out


def card(rows, **kw):
    c, text, _ = state(lasting_temps=rows, **kw)
    return c, c["verdict"], text


class Evening(unittest.TestCase):
    def assert_held(self, rows):
        c, v, _ = card(rows)
        self.assertTrue(c["lasting_covers"])
        self.assertEqual((v["state"], v["head"]), (4, "低溫持續"))

    def assert_not_held(self, rows, start_text):
        c, v, text = card(rows)
        plain = card(temps("01-05 00", "01-05 00"))[1]      # 沒有任何持續段時的主標
        self.assertFalse(c["lasting_covers"])
        self.assertEqual((v["state"], v["head"]), (plain["state"], plain["head"]))
        self.assertIn(start_text, v["basis"])
        self.assertIn("低溫持續：竹東", text)
        self.assertIn(start_text, text)

    def test_covers_tomorrow(self):
        self.assert_held(temps("12-29 06", "12-30 12"))     # 明天開始
        self.assert_held(temps("12-27 12", "12-31 00"))     # 已開始、跨過明天

    def test_ends_tomorrow(self):
        self.assert_held(temps("12-28 00", "12-29 09"))     # 剛好明天結束
        self.assert_held(temps("12-28 00", "12-29 00"))     # 最後一點＝明天 0 時，算含明天

    def test_ends_today(self):
        self.assert_not_held(temps("12-27 12", "12-28 23"), "自 12月27日 12 時起")

    def test_starts_late_tomorrow_or_later(self):
        self.assert_held(temps("12-29 23", "12-31 06"))     # 明天 23 時開始，算含明天
        self.assert_not_held(temps("12-30 00", "12-31 06"), "竹東自 12月30日 0 時起")

    def test_board_example(self):
        c, v, _ = card(temps("01-01 06", "01-02 09", last=datetime(2027, 1, 2, 12)))
        self.assertNotIn("低溫持續", v["head"])
        self.assertIn("竹東自 1月1日 6 時起連續約 27 小時在 13° 以下", v["basis"])

    def test_alert_and_cold_wave_keep_their_headline(self):
        rows = temps("12-31 06", "01-02 00")
        alert = card(rows, alert="橙色")[1]
        self.assertTrue(alert["head"].startswith("低溫特報生效中"), alert["head"])
        wave = card(rows, taipei=9)[1]
        self.assertTrue(wave["head"].startswith("寒流"), wave["head"])
        for v in (alert, wave):
            self.assertIn("12月31日 6 時起", v["basis"])

    def test_later_run_covering_tomorrow_wins_over_earlier_run_ending_today(self):
        rows = temps("12-27 00", "12-28 01")
        second = dict(temps("12-29 00", "12-30 06"))
        rows = [(t, min(v, second[t])) for t, v in rows]
        c, v, _ = card(rows)
        self.assertTrue(c["lasting_covers"])
        self.assertIn("12月29日 0 時起", c["lasting"])
        self.assertEqual(v["head"], "低溫持續")

    def test_cold_duration_sentence_unchanged(self):
        sec = {"ok": True, "fetched": NOW.isoformat(),
               "data": {"溫度": [{"t": t, "Temperature": str(v)} for t, v in temps("12-31 06", "01-02 00")]}}
        self.assertEqual(insights.cold_run(sec, NOW, "2026-12-29"), (insights.cold_duration(sec, NOW), False))


@unittest.skipUnless(os.path.exists("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"), "缺 Noto CJK")
class Morning(unittest.TestCase):
    def test_lasting_line_comes_after_headline(self):
        try:
            from PIL import ImageDraw
        except ImportError:
            self.skipTest("缺 Pillow")
        duration = "竹東自 12月31日 6 時起連續約 27 小時在 13° 以下"
        seen, real = [], ImageDraw.ImageDraw.text

        def spy(self_, xy, s, *a, **k):
            seen.append((xy[1], s))
            return real(self_, xy, s, *a, **k)

        regs = [{"name": n, "lo": 17, "hi": 23, "pops": [10, 10, 10], "rh": 70, "wx": ["多雲"], "count": 1, "total": 1}
                for n in ("北、桃", "竹、苗", "中～嘉", "南高屏", "宜花", "東")]
        with mock.patch.object(ImageDraw.ImageDraw, "text", spy), \
                mock.patch.object(morning, "kind", lambda r: "cloud"):
            morning.render(os.devnull, datetime(2026, 12, 29, 5, 40, tzinfo=fetch.TPE), regs, "假資料",
                           headline="明天明顯轉涼，竹東高溫降約 5°。", duration=duration)
        y = {s: yy for yy, s in seen}
        self.assertLess(y["明天明顯轉涼，竹東高溫降約 5°。"], y[duration])


if __name__ == "__main__":
    unittest.main()
