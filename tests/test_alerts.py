"""2026-12-24：低溫特報推播與天氣晚報。特報樣本是假資料（欄位依 coldalert 的假設）。"""
import json, os, sys, tempfile, unittest
from datetime import datetime, timedelta
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import coldalert, evening, fetch

TPE = fetch.TPE
NOW = datetime(2026, 12, 24, 19, 10, tzinfo=TPE)
ENV = {"CWA_API_KEY": "k", "LINE_TOKEN": "t", "LINE_USER_ID": "u"}


def info(color="橙色", towns=("新竹縣竹東鎮", "臺北市中正區"), expires="2026-12-27T12:00:00+08:00", head="低溫特報"):
    return {"headline": head, "language": "zh-TW", "onset": "2026-12-25T12:00:00+08:00", "expires": expires,
            "description": "強烈冷氣團南下。", "parameter": [{"valueName": "alert_color", "value": color}],
            "area": [{"areaDesc": t} for t in towns]}


def records(*infos):
    return {"info": list(infos)}


class Cold(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.state = os.path.join(self.dir, "s.json")
        self.sent = []

    def run_once(self, *infos, env=ENV, ok=True, now=NOW, get=None):
        def send(token, user, text, key):
            self.sent.append(text)
            return ok
        return coldalert.run(self.dir, self.state, env, now, get=get or (lambda *a: records(*infos)), send=send)

    def test_new_once_then_quiet(self):
        self.assertTrue(self.run_once(info()))
        self.assertFalse(self.run_once(info()))
        self.assertEqual(len(self.sent), 1)
        for part in ("新發布", "橙色燈號", "竹東：在名單內", "新竹縣", "有效：12/25 12:00～12/27 12:00"):
            self.assertIn(part, self.sent[0])

    def test_upgrade_pushes_downgrade_does_not(self):
        self.run_once(info("黃色"))
        self.assertTrue(self.run_once(info("橙色")))
        self.assertFalse(self.run_once(info("黃色")))
        self.assertFalse(self.run_once(info("橙色")))       # 回到推過的最高燈號不重推
        self.assertEqual(len(self.sent), 2)

    def test_zhudong_added(self):
        self.run_once(info(towns=("臺北市中正區",)))
        self.assertIn("竹東：不在名單內", self.sent[0])
        self.assertTrue(self.run_once(info()))
        self.assertIn("新增竹東", self.sent[1])

    def test_grouped_by_color(self):
        self.run_once(info("橙色", ("新竹縣竹東鎮",)), info("黃色", ("臺北市中正區",)))
        self.assertIn("橙色燈號 新竹縣；黃色燈號 臺北市", self.sent[0])

    def test_expired_and_lifted_ignored(self):
        self.assertFalse(self.run_once(info(expires="2026-12-24T12:00:00+08:00"), info(head="解除低溫特報")))
        self.assertEqual(self.sent, [])

    def test_send_failure_retries(self):
        self.assertFalse(self.run_once(info(), ok=False))
        self.assertTrue(self.run_once(info()))

    def test_bad_data_or_settings_never_push(self):
        def boom(*a):
            raise RuntimeError("HTTP 500")
        self.assertFalse(self.run_once(get=boom))
        self.assertFalse(self.run_once(get=lambda *a: {"x": 1}))
        self.assertFalse(self.run_once(info(), env={}))
        self.assertFalse(self.run_once(info(), env={"CWA_API_KEY": "k"}))
        self.assertEqual(self.sent, [])
        self.assertFalse(os.path.exists(self.state))

    def test_our_grade_uses_taipei(self):
        act = coldalert.parse(records(info()), NOW)
        text = coldalert.our_grade({"2026-12-26": 10.0, "2026-12-30": 9.0}, act, NOW)
        self.assertEqual(text, "本站分級（台北預報低溫）：12/26 10°寒流")


def forecast():
    hourly = {"溫度": [{"t": f"2026-12-25T{h:02d}:00:00+08:00", "Temperature": str(14 + (8 if h == 15 else 0))} for h in (0, 6, 15, 21)],
              "3小時降雨機率": [{"t": "2026-12-25T06:00:00+08:00", "ProbabilityOfPrecipitation": "30"}]}
    weekly = {"最低溫度": [{"t": f"2026-12-{d}T06:00:00+08:00", "MinTemperature": str(v)} for d, v in ((25, 14), (26, 10), (27, 9))],
              "最高溫度": [{"t": f"2026-12-{d}T06:00:00+08:00", "MaxTemperature": str(v)} for d, v in ((25, 22), (26, 15), (27, 14))]}
    return {"hourly": {"ok": True, "data": hourly}, "weekly": {"ok": True, "data": weekly}}


def county_records():
    names = [c for _, cs in evening.morning.REGIONS for c in cs]
    el = lambda n, k, v: {"ElementName": n, "Time": [{"DataTime": "2026-12-25T12:00:00+08:00", "ElementValue": [{k: v}]}]}
    return {"Locations": [{"Location": [{"LocationName": c, "WeatherElement": [
        el("溫度", "Temperature", "18"), el("3小時降雨機率", "ProbabilityOfPrecipitation", "30"),
        el("天氣現象", "Weather", "陰"), el("相對濕度", "RelativeHumidity", "70")]} for c in names]}]}


class Evening(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.state = os.path.join(self.dir, "s.json")
        self.sent = []
        self.write(forecast())

    def write(self, fc):
        with open(os.path.join(self.dir, "forecast.json"), "w", encoding="utf-8") as f:
            json.dump(fc, f, ensure_ascii=False)

    def run_once(self, now=NOW, ok=True, mode="auto"):
        def get(dataset, key):
            return records(info()) if dataset == coldalert.DATASET else county_records()
        def send(token, user, text, key):
            self.sent.append((text, key))
            return ok
        return evening.run(self.dir, self.state, {**ENV, "EVENING_MODE": mode}, now, get=get, send=send)

    def test_content(self):
        self.assertTrue(self.run_once())
        text = self.sent[0][0]
        for part in ("明天 12/25 竹東", "氣溫 14–22°，溫差 8°", "上午 30%", "晚上 無資料", "高溫下降", "竹東在名單內（橙色燈號）"):
            self.assertIn(part, text)

    def test_five_region_names_not_repeated(self):
        self.run_once()
        lines = self.sent[0][0].split("\n")
        for name, _ in evening.morning.REGIONS:
            self.assertEqual(sum(l.startswith(name + "：") for l in lines), 1, name)

    def test_once_per_night_and_window(self):
        self.assertFalse(self.run_once(now=NOW.replace(hour=18)))
        self.assertTrue(self.run_once())
        self.assertFalse(self.run_once(now=NOW + timedelta(minutes=10)))
        self.assertEqual(len(self.sent), 1)

    def test_retry_limit_and_same_key(self):
        for i in range(evening.MAX_TRIES + 3):
            self.run_once(now=NOW + timedelta(minutes=10 * i), ok=False)
        self.assertEqual(len(self.sent), evening.MAX_TRIES)
        self.assertEqual(len({k for _, k in self.sent}), 1)

    def test_preview_never_sends(self):
        self.assertFalse(self.run_once(mode="preview"))
        self.assertEqual(self.sent, [])

    def test_waits_when_forecast_missing(self):
        self.write({})
        self.assertFalse(self.run_once())
        self.assertTrue(self.run_once(now=NOW.replace(hour=20)))
        self.assertIn("不寫高低溫", self.sent[0][0])

    def test_old_stale_data_not_used(self):
        fc = forecast()
        for sec in fc.values():
            sec.update(stale=True, fetched="2026-12-24T01:00:00+08:00")
        self.write(fc)
        self.run_once(now=NOW.replace(hour=20))
        self.assertNotIn("氣溫 14", self.sent[0][0])


if __name__ == "__main__":
    unittest.main()
