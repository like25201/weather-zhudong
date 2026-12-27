#!/usr/bin/env python3
"""任務 20261227-01 版面預覽。預設全部假資料；可用真值覆蓋各縣市低高溫：
python3 docs/preview/20261227/make_preview.py counties.json　（格式 {"新竹縣": [8, 12], ...}）
沒給到的縣市仍是假資料，圖上照樣標示。需 Pillow 與 Noto CJK。"""
import json, os, sys
from datetime import datetime
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..", "..")
sys.path[:0] = [os.path.join(ROOT, "scripts")]
import evening, eveningcard, fetch, insights, morning, scene, synoptic

real = json.load(open(sys.argv[1], encoding="utf-8")) if len(sys.argv) > 1 else {}
FAKE = {"臺北市": (11, 14), "新北市": (9, 14), "桃園市": (10, 13), "新竹市": (11, 13), "新竹縣": (8, 13), "苗栗縣": (10, 14)}
counties = [c for _, cs in morning.REGIONS for c in cs]
temps = {c: tuple(real.get(c) or FAKE.get(c, (13, 21))) for c in counties}
TAG = "OPENMETEO" if len(sys.argv) > 2 and sys.argv[2] == "open-meteo" else "FAKE"
OM = len(sys.argv) > 2 and sys.argv[2] == "open-meteo"      # 第二參數：覆蓋值是 Open-Meteo 所在地值
label = ("六縣市為 Open-Meteo 所在地值（非氣象署）、其餘假資料" if OM else
         "假資料版面示意" if not set(counties) <= set(real) else "縣市低高溫為真值、其餘假資料")
now = datetime(2026, 12, 27, 5, 40, tzinfo=fetch.TPE)
today, tomorrow = "2026-12-27", "2026-12-28"


def records(*a):
    def el(name, key, vals):
        return {"ElementName": name, "Time": [{"StartTime": f"{d}T{h:02d}:00:00+08:00", "ElementValue": [{key: str(v)}]}
                                              for d in (today, tomorrow) for h, v in vals]}
    return {"Locations": [{"Location": [{"LocationName": c, "WeatherElement": [
        el("溫度", "Temperature", [(6, temps[c][0]), (12, temps[c][1]), (18, temps[c][0]), (21, temps[c][0])]),
        el("3小時降雨機率", "ProbabilityOfPrecipitation", [(6, 10), (12, 10), (18, 10)]),
        el("天氣現象", "Weather", [(6, "晴"), (12, "晴"), (18, "晴")]),
        el("相對濕度", "RelativeHumidity", [(6, 70)])]} for c in counties]}]}


def rows(key, vals, hours):
    return [{"t": f"{d}T{h:02d}:00:00+08:00", key: str(v)} for d in (today, tomorrow) for h, v in zip(hours, vals)]


H = list(range(0, 24, 3))
hourly = {"ok": True, "fetched": now.isoformat(), "data": {
    "溫度": rows("Temperature", (6, 6, 7, 10, 12, 11, 9, 8), H), "風速": rows("WindSpeed", [1] * 8, H),
    "露點溫度": rows("DewPoint", [5] * 8, H), "相對濕度": rows("RelativeHumidity", [70] * 8, H),
    "3小時降雨機率": rows("ProbabilityOfPrecipitation", [10] * 8, H),
    "天氣現象": [{**r, "end": r["t"][:11] + f"{int(r['t'][11:13]) + 3:02d}" + r["t"][13:]} if r["t"][11:13] != "21" else r
             for r in rows("Weather", ["晴"] * 8, H)]}}
taipei = {"ok": True, "data": {"最低溫度": [{"t": f"{d}T06:00:00+08:00", "MinTemperature": "10"} for d in (today, tomorrow)]}}
fc = {"hourly": hourly, "taipei": taipei}
stations = [{"lat": 25.0, "lon": 121.5, "wdir": 45, "wind": 5, "gust": 10, "name": "x", "pres": 1028} for _ in range(20)]

data = morning.counties(records())
regs = morning.regions({c: morning.county_summary(data[c], today) for c in counties})
sketch = scene.facts(regs, stations, now, "", now)
sketch["quiet_pressure"] = True
morning.render(os.path.join(HERE, f"morning-{TAG}.jpg"), now, regs, label, sketch=sketch,
               headline=f"【{label}】今天台北低溫 10°（預報達寒流）。",
               judgement=synoptic.judge(stations, hourly["data"], "", now, obs_time=now, cold_wave=True),
               radiative=insights.radiative_cooling(hourly, tomorrow, now))
card = {}
evening.compose(fc, now.replace(hour=19, minute=0), "k", records, None, card)
card["alert"] = {"state": "unknown"}
eveningcard.draw(card, label).save(os.path.join(HERE, f"evening-card-{TAG}.jpg"), "JPEG", quality=90)
insights.render_distribution(os.path.join(HERE, f"site-distribution-{TAG}.jpg"),
                             morning.distribution_periods(data, today), label)
insights.render_outlook(os.path.join(HERE, f"site-outlook-{TAG}.jpg"), [("竹東", [{"date": today, "lo": 8 if OM else 6, "hi": 13 if OM else 12, "pop": 10}, {"date": tomorrow, "lo": 6, "hi": 12, "pop": 10}])]
                        + morning.outlook_region_days(data, now), label)
for n in ("morning", "evening-card"):          # 手機寬度縮圖
    from PIL import Image
    with Image.open(os.path.join(HERE, f"{n}-{TAG}.jpg")) as m:
        m.resize((360, round(m.height * 360 / m.width)), Image.LANCZOS).save(os.path.join(HERE, f"{n}-{TAG}-phone.jpg"), quality=90)
print(label, [(r["name"], r["lo"], r["hi"], morning.phrase(r)) for r in regs])
