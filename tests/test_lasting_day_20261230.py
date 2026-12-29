"""低溫持續段不含當天／明天時不搶主標（瓜瓜 2026-12-30 07:45）。晚報邊界：段含明天、不含明天、剛好明天結束。"""
import unittest
from datetime import datetime, timedelta

import evening_states as es
import fetch, insights

NOW = es.NOW                                            # 2026-12-28 19:10，明天＝12/29


def temps(start, end):
    """12/28 00 時到 12/31 21 時逐 3 小時；[start, end] 內 11°，其餘 18°。"""
    t, out = datetime(2026, 12, 28, tzinfo=fetch.TPE), []
    while t <= datetime(2026, 12, 31, 21, tzinfo=fetch.TPE):
        out.append((t.isoformat(), 11 if start <= t <= end else 18))
        t += timedelta(hours=3)
    return out


def at(d, h):
    return datetime(2026, 12, d, h, tzinfo=fetch.TPE)


def run(start, end, **over):
    card, text, _ = es.state(**{"today": 23, **over, "lasting_temps": temps(start, end)})
    return card, text


class Evening(unittest.TestCase):
    def test_covers_tomorrow_keeps_head(self):
        card, _ = run(at(29, 0), at(30, 6))
        self.assertEqual((card["lasting_covers"], card["verdict"]["state"]), (True, 4))
        self.assertIn("低溫持續", card["verdict"]["head"])

    def test_starts_after_tomorrow_goes_to_basis(self):
        card, text = run(at(30, 6), at(31, 9))
        v = card["verdict"]
        self.assertFalse(card["lasting_covers"])
        self.assertNotEqual(v["state"], 4)
        self.assertNotIn("低溫持續", v["head"])
        self.assertIn("自 12月30日 6 時起", v["basis"])
        self.assertIn("自 12月30日 6 時起", text)

    def test_ends_tomorrow_still_counts(self):
        card, _ = run(at(28, 0), at(29, 0))              # 最後一個低溫點剛好落在明天 0 時
        self.assertEqual((card["lasting_covers"], card["verdict"]["state"]), (True, 4))

    def test_ends_today_does_not_count(self):
        card, _ = run(at(27, 0), at(28, 21))
        self.assertTrue(card["lasting"] is None or not card["lasting_covers"])
        self.assertNotIn("低溫持續", card["verdict"]["head"])

    def test_alert_head_when_lasting_is_later(self):
        card, _ = run(at(30, 6), at(31, 9), alert="橙色")
        self.assertIn("低溫特報生效中", card["verdict"]["head"])
        self.assertIn("自 12月30日 6 時起", card["verdict"]["basis"])


class Segment(unittest.TestCase):
    def test_picks_segment_covering_the_day(self):
        rows = []
        t = datetime(2026, 12, 28, tzinfo=fetch.TPE)
        while t <= datetime(2027, 1, 2, tzinfo=fetch.TPE):
            cold = t <= at(29, 3) or t >= datetime(2026, 12, 31, tzinfo=fetch.TPE)
            rows.append({"t": t.isoformat(), "Temperature": "11" if cold else "18"})
            t += timedelta(hours=3)
        sec = {"ok": True, "data": {"溫度": rows}}
        first, covers = insights.cold_segment(sec, at(28, 1), "2026-12-30")
        self.assertFalse(covers)
        self.assertIn("12月28日", first)
        later, covers = insights.cold_segment(sec, at(28, 1), "2026-12-31")
        self.assertTrue(covers)
        self.assertIn("12月31日", later)


if __name__ == "__main__":
    unittest.main()
