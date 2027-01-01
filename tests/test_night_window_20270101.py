"""任務 20270101-02：夜雨只在清晨取觀測，下午重建沿用早上判定，不得把濕冷洗掉。
數值取自 2027-01-01 實況（竹苗 11–14°、降雨 20%、竹東周邊清晨 6/6 站有雨、下午 0/6 站）。"""
import json, os, sys, tempfile, unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import morning

TPE = timezone(timedelta(hours=8))
DAY = "2027-01-01"


def at(hour, minute=0, day=1):
    return datetime(2027, 1, day, hour, minute, tzinfo=TPE)


def obs(now, mm):
    rows = [{"county": "新竹縣", "km": 5, "h6": mm, "time": now.isoformat()} for _ in range(6)]
    return {"ok": True, "fetched": now.isoformat(), "data": rows}


def county(hours):
    """hours：預報還剩哪些時段（下午抓到的只剩下午以後）。"""
    def rows(key, value):
        return [{"t": f"{DAY}T{h:02d}:00:00+08:00", key: value(h)} for h in hours]
    return {"溫度": rows("Temperature", lambda h: 14 if h == 12 else 11),
            "3小時降雨機率": rows("ProbabilityOfPrecipitation", lambda h: 20),
            "天氣現象": rows("Weather", lambda h: "陰"),
            "相對濕度": rows("RelativeHumidity", lambda h: 74)}


class NightRecord(unittest.TestCase):
    SAVED = {"night_rain": {"date": DAY, "regions": {"竹、苗": [True, 6, 6, 6, 6]}}}

    def wet(self, state, now, mm):
        return morning.night_record(obs(now, mm), state, now).get("竹、苗", [None])[0]

    def test_morning_uses_observation(self):
        for now in (at(5, 40), at(7, 59)):
            self.assertIs(self.wet(self.SAVED, now, 0), False)
            self.assertIs(self.wet(None, now, 2), True)

    def test_after_morning_keeps_saved_verdict(self):
        for now in (at(8, 0), at(13, 30), at(22, 0)):
            self.assertIs(self.wet(self.SAVED, now, 0), True)
        dry = {"night_rain": {"date": DAY, "regions": {"竹、苗": [False, 0, 6, 0, 6]}}}
        self.assertIs(self.wet(dry, at(13, 30), 9), False)      # 白天才下雨不算夜雨

    def test_no_record_today_is_unknown(self):
        self.assertIsNone(self.wet(None, at(13, 30), 9))
        self.assertIsNone(self.wet({"night_rain": None}, at(13, 30), 9))
        self.assertIsNone(self.wet(self.SAVED, at(13, 30, day=2), 9))       # 昨天的紀錄不沿用

    def test_morning_observation_outage_keeps_saved(self):
        self.assertIs(morning.night_record({}, self.SAVED, at(6, 10))["竹、苗"][0], True)


class AfternoonRebuild(unittest.TestCase):
    def build(self, tmp, now, hours, mm):
        site, statedir = os.path.join(tmp, "site"), os.path.join(tmp, "state")
        os.makedirs(site, exist_ok=True)
        with open(os.path.join(site, "obs.json"), "w", encoding="utf-8") as f:
            json.dump({"rain": obs(now, mm)}, f)
        hourly = {"ok": True, "data": county(hours)}
        with open(os.path.join(site, "forecast.json"), "w", encoding="utf-8") as f:
            json.dump({"hourly": hourly}, f)
        seen = {}

        def draw(path, now, regs, note, surface, rainmap, **kw):
            seen.update(kw, regs=regs)
            open(path, "wb").write(b"x")

        data = {c: county(hours) for _, cs in morning.REGIONS for c in cs}
        with mock.patch.object(morning, "counties", lambda records: data), \
             mock.patch.object(morning, "rain_map", lambda outdir, now: (None, None, True)):
            self.assertTrue(morning.build(site, statedir, now, "send", "x", get_records=dict, draw=draw,
                                          get_week=dict))
        cell = next(r for r in seen["regs"] if r["name"] == "竹、苗")
        return morning.phrase(cell), morning.kind(cell), " ".join(seen.get("judgement") or [])

    def test_afternoon_rebuild_stays_wet_cold(self):
        with tempfile.TemporaryDirectory() as tmp:
            early = self.build(tmp, at(5, 42), range(6, 24, 3), 2)
            late = self.build(tmp, at(13, 30), range(12, 24, 3), 0)
            again = self.build(tmp, at(15, 0), range(15, 24, 3), 0)       # 重建兩次紀錄仍在
        for word, icon, said in (early, late, again):
            self.assertEqual((word, icon), ("濕冷", "cloud"))
            self.assertIn("全天濕冷", said)
            self.assertIn("夜裡雨量站有雨", said)


if __name__ == "__main__":
    unittest.main()
