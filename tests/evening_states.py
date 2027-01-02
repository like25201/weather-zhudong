"""任務 20261228-01：晚報圖卡九種狀態的假資料（測試與預覽共用）。全部是編的數字，只走正式的 compose 流程。"""
import contextlib, io, os, sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import coldalert, evening, fetch, morning

NOW = datetime(2026, 12, 28, 19, 10, tzinfo=fetch.TPE)
DAY = "2026-12-29"


def county_records():
    names = [c for _, cs in morning.REGIONS for c in cs]
    el = lambda n, k, *vs: {"ElementName": n, "Time": [{"DataTime": f"{DAY}T{h:02d}:00:00+08:00", "ElementValue": [{k: v}]}
                                                    for h, v in zip((6, 12), vs)]}
    return {"Locations": [{"Location": [{"LocationName": c, "WeatherElement": [
        el("溫度", "Temperature", "17", "23"), el("3小時降雨機率", "ProbabilityOfPrecipitation", "30"),
        el("天氣現象", "Weather", "陰"), el("相對濕度", "RelativeHumidity", "70")]} for c in names]}]}


def alert_records(color="橙色"):
    return {"info": [{"headline": "低溫特報", "language": "zh-TW", "onset": DAY + "T00:00:00+08:00",
                      "expires": "2026-12-30T12:00:00+08:00", "parameter": [{"valueName": "alert_color", "value": color}],
                      "area": [{"areaDesc": "新竹縣竹東鎮"}]}]}


def state(lo=18, hi=23, pops=(10, 10, 10, 10), wx="多雲", today=None, taipei=17, felt=(17, 24), rh=70,
          alert=None, wind=3, dew=15, later=((18, 23, 10), (18, 23, 10)), lasting_temps=None, alert_fail=False):
    """回傳 (card, 文字版, log)。felt=(最低體感@5時, 下午最高體感) 或 None。later=之後兩天 (低, 高, 雨)。"""
    t = lambda h, d=DAY: f"{d}T{h:02d}:00:00+08:00"
    temps = lasting_temps or [(t(h), lo if h < 9 else hi if 12 <= h <= 15 else (lo + hi) // 2) for h in range(0, 24, 3)]
    hourly = {
        "溫度": [{"t": k, "Temperature": str(v)} for k, v in temps],
        "3小時降雨機率": [{"t": t(h), "ProbabilityOfPrecipitation": str(p)} for h, p in zip((0, 6, 12, 18), pops)],
        "天氣現象": [{"t": t(h), "end": t(h + 3) if h < 21 else "2026-12-30T00:00:00+08:00", "Weather": wx}
                 for h in range(0, 24, 3)],
        "風速": [{"t": t(h), "WindSpeed": str(wind)} for h in range(0, 24, 3)],
        "露點溫度": [{"t": t(h), "DewPoint": str(dew)} for h in range(0, 24, 3)],
        "相對濕度": [{"t": t(h), "RelativeHumidity": str(rh)} for h in range(0, 24, 3)]}
    days = [(DAY, lo, hi, max(pops))] + [((datetime.fromisoformat(DAY) + timedelta(days=i + 1)).date().isoformat(), *d)
                                         for i, d in enumerate(later)]
    el = lambda k, i: [{"t": d[0] + "T06:00:00+08:00", k: str(d[i])} for d in days]
    fc = {"hourly": {"ok": True, "fetched": NOW.isoformat(), "data": hourly},
          "weekly": {"ok": True, "data": {"最低溫度": el("MinTemperature", 1), "最高溫度": el("MaxTemperature", 2),
                                          "12小時降雨機率": el("ProbabilityOfPrecipitation", 3)}},
          "taipei": {"ok": True, "data": {"最低溫度": [{"t": t(6), "MinTemperature": str(taipei)}]}}}
    doc = None
    if felt:
        doc = {"fetched": NOW.isoformat(), "data": [
            {"t": t(h), "at": felt[0] if h == 5 else felt[1] if h == 14 else (felt[0] + felt[1]) / 2}
            for h in range(24)]}

    def get(dataset, key):
        if dataset != coldalert.DATASET:
            return county_records()
        if alert_fail:
            raise RuntimeError("HTTP 500")
        return alert_records(alert) if alert else {"info": []}

    card = {"today_hi": today}
    log = io.StringIO()
    with contextlib.redirect_stdout(log):
        text, card["has_home"] = evening.compose(fc, NOW, "k", get, doc, card)
    return card, text, log.getvalue()


# 編號 → (檔名, 說明, 參數)；數字照任務卡的舉例
NINE = {
    1: ("sunny", "風和日麗無雨", dict(lo=18, hi=26, pops=(0, 10, 10, 0), wx="晴", today=25, felt=(18, 27), later=((18, 26, 10), (19, 27, 10)))),
    2: ("all-day-rain", "全天雨濕冷", dict(lo=15, hi=20, pops=(70, 70, 60, 70), wx="短暫陣雨", rh=85, today=20, taipei=16, felt=(14, 20), later=((16, 22, 60), (17, 24, 20)))),
    3: ("part-rain", "時段雨", dict(lo=16, hi=22, pops=(80, 70, 20, 10), wx="多雲短暫雨", today=21, felt=(16, 22), later=((17, 24, 10), (18, 25, 10)))),
    4: ("cold-alert", "寒流＋橙色特報", dict(lo=7, hi=13, pops=(10, 10, 10, 10), wx="多雲", today=15, taipei=9, felt=(4, 12), alert="橙色", later=((8, 14, 10), (10, 18, 10)),
        lasting_temps=[(f"2026-12-{d}T{h:02d}:00:00+08:00", 7 if h < 9 else 13 if d == 29 else 18 if h == 15 else 11) for d in (29, 30) for h in range(0, 24, 3)])),
    5: ("big-diff", "乾冷大溫差／輻射冷卻", dict(lo=6, hi=20, pops=(0, 0, 0, 0), wx="晴", today=18, taipei=13, felt=(5, 20), rh=50, wind=1, dew=3, later=((8, 21, 0), (10, 22, 10)))),
    6: ("front", "鋒面驟降", dict(lo=15, hi=18, pops=(60, 70, 70, 50), wx="陰短暫雨", today=25, taipei=15, felt=(13, 17), later=((13, 17, 60), (14, 20, 30)))),
    7: ("hot-pm-rain", "炎熱午後雨", dict(lo=27, hi=34, pops=(10, 20, 70, 30), wx="多雲午後短暫雷陣雨", today=33, taipei=28, felt=(28, 37), later=((27, 34, 40), (27, 33, 40)))),
    8: ("overcast", "陰天普通", dict(lo=19, hi=23, pops=(30, 30, 20, 20), wx="陰", today=23, taipei=19, felt=(19, 23), later=((19, 24, 20), (19, 23, 20)))),
    9: ("incomplete", "資料不完整", dict(lo=17, hi=22, pops=(30, 40, 30, 20), wx="多雲", today=22, felt=None, alert_fail=True, later=((17, 23, 20), (18, 23, 20)))),
}
