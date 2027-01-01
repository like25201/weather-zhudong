"""任務 20270101-02 追補（瓜瓜 2027-01-01 16:17）：08:00 起重建沿用早上早報的體感、低溫持續、
早時段與雨率，不得用午後資料重算洗掉；當天沒有清晨紀錄就不猜，圖上標明。"""
import json, os, sys, tempfile, unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import morning

TPE = timezone(timedelta(hours=8))
DAY = "2027-01-01"


def at(hour, minute=0, day=1):
    return datetime(2027, 1, day, hour, minute, tzinfo=TPE)


def county(start, morning_pop):
    """start：預報最早還剩的時段。早上降雨機率 morning_pop，午後 30。"""
    def rows(key, value, hours):
        return [{"t": f"{DAY}T{h:02d}:00:00+08:00", key: value(h)} for h in hours if h >= start]
    slots = range(6, 24, 3)
    return {"溫度": rows("Temperature", lambda h: 12, slots),
            "3小時降雨機率": rows("ProbabilityOfPrecipitation", lambda h: morning_pop if h < 12 else 30, slots),
            "天氣現象": rows("Weather", lambda h: "陰", slots),
            "相對濕度": rows("RelativeHumidity", lambda h: 74, slots)}


def run(tmp, now, start, morning_pop=70):
    """跑一次 build，回傳送進畫圖的參數。體感、低溫持續、示意圖走假的取值函式：午後版取不到。"""
    site, statedir = os.path.join(tmp, "site"), os.path.join(tmp, "state")
    os.makedirs(site, exist_ok=True)
    seen = {}

    def draw(path, now, regs, note, surface, rainmap, **kw):
        seen.update(kw, regs=regs, note=note)
        open(path, "wb").write(b"x")

    early = start < 12
    data = {c: county(start, morning_pop) for _, cs in morning.REGIONS for c in cs}
    def dist(path, periods, stamp):
        seen["dawn_label"], seen["dawn"] = periods[0]
        return True

    with mock.patch.object(morning, "counties", lambda records: data), \
         mock.patch.object(morning.insights, "render_distribution", dist), \
         mock.patch.object(morning, "rain_map", lambda outdir, now: (None, None, True)), \
         mock.patch.object(morning.feel, "today_line", lambda *a: "竹東今天 11–13°，晚上體感約 7°" if early else None), \
         mock.patch.object(morning.insights, "cold_duration", lambda *a, **k: "連續約 30 小時在 13° 以下" if early else None):
        assert morning.build(site, statedir, now, "send", "x", get_records=dict, draw=draw, get_week=dict)
    return seen


def saved(tmp):
    with open(os.path.join(tmp, "state", "state.json"), encoding="utf-8") as f:
        return json.load(f).get("morning_snap")


def pops(seen, name="北、桃"):
    return next(r["pops"] for r in seen["regs"] if r["name"] == name)


class Rebuild(unittest.TestCase):
    def test_afternoon_rebuild_keeps_morning_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            early = run(tmp, at(5, 42), 6)
            late = run(tmp, at(13, 30), 12)
            again = run(tmp, at(15, 0), 15)           # 第二次重建紀錄仍在
        self.assertEqual(pops(early), [70, 30, 30])
        for seen in (late, again):
            self.assertEqual(pops(seen), [70, 30, 30])
            self.assertEqual(seen["sketch"]["pops"]["北、桃"], 70)
            for key in ("home", "duration"):
                self.assertEqual(seen[key], early[key])
            self.assertEqual(seen.get("judgement"), early.get("judgement"))
            self.assertIn("清晨數值沿用 05:42", seen["note"])

    def test_morning_rebuild_recomputes(self):
        with tempfile.TemporaryDirectory() as tmp:
            run(tmp, at(5, 42), 6)
            seen = run(tmp, at(7, 59), 6, morning_pop=40)
            self.assertEqual(pops(seen), [40, 30, 30])
            self.assertNotIn("清晨", seen["note"])
            self.assertEqual(pops(run(tmp, at(8, 0), 6, morning_pop=90)), [40, 30, 30])

    def test_no_record_degrades_and_says_so(self):
        with tempfile.TemporaryDirectory() as tmp:
            seen = run(tmp, at(13, 30), 12)
            self.assertIsNone(saved(tmp))                # 午後資料不當清晨紀錄存
        self.assertEqual(pops(seen), [None, 30, 30])
        self.assertNotIn("home", seen)
        self.assertNotIn("duration", seen)
        self.assertIn("無清晨紀錄", seen["note"])

    def test_distribution_dawn_row_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            early = run(tmp, at(5, 42), 6)
            late = run(tmp, at(13, 30), 12)
            again = run(tmp, at(15, 0), 15)
        self.assertEqual(early["dawn_label"], "清晨")
        self.assertEqual(early["dawn"][0]["temp"], 12)
        for seen in (late, again):
            self.assertEqual(seen["dawn"], early["dawn"])
            self.assertEqual(seen["dawn_label"], "清晨（沿用 05:42）")

    def test_distribution_without_record_is_marked(self):
        with tempfile.TemporaryDirectory() as tmp:
            seen = run(tmp, at(13, 30), 12)
        self.assertIsNone(seen["dawn"][0]["temp"])
        self.assertEqual(seen["dawn_label"], "清晨（無清晨紀錄，可能缺）")

    def test_yesterday_record_is_not_used(self):
        state = {"morning_snap": {"date": DAY}}
        self.assertIsNotNone(morning.morning_snapshot(state, at(13)))
        self.assertIsNone(morning.morning_snapshot(state, at(13, day=2)))
        self.assertIsNone(morning.morning_snapshot(state, at(6)))


if __name__ == "__main__":
    unittest.main()
