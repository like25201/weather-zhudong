#!/usr/bin/env python3
"""抓氣象署開放資料，整理成網頁用的小型 JSON。授權碼只讀環境變數 CWA_API_KEY。"""
import json, math, os, re, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

BASE = "https://opendata.cwa.gov.tw/api/v1/rest/datastore/"
TPE = timezone(timedelta(hours=8))
TOWN = "竹東鎮"
HOME = (24.736, 121.090)  # 竹東鎮中心概略座標


def now():
    return datetime.now(TPE).isoformat(timespec="seconds")


def get(dataset, key, params=None, timeout=60, tries=3):
    q = {"Authorization": key, "format": "JSON", **(params or {})}
    url = BASE + dataset + "?" + urllib.parse.urlencode(q)
    err = "未知錯誤"
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=timeout) as r:
                data = json.load(r)
            if str(data.get("success")).lower() != "true":
                raise ValueError("success 不是 true")
            return data["records"]
        except urllib.error.HTTPError as e:      # 不可印出 url（含授權碼）
            err = f"HTTP {e.code}"
        except Exception as e:
            err = type(e).__name__
        if attempt + 1 < tries:
            time.sleep(3 * (attempt + 1))
    raise RuntimeError(err)


def num(v):
    """觀測值轉數字。X、負的缺值代碼 → None。"""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(f) or f <= -90:
        return None
    return f


def rain(v):
    """雨量：T=雨跡、-98=連續6小時無降水、其他負值=缺值。"""
    if v == "T":
        return "T"
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if f == -98:
        return 0.0
    return f if math.isfinite(f) and f >= 0 else None


def dig(d, *path):
    for p in path:
        if not isinstance(d, dict):
            return None
        d = d.get(p)
    return d


def coords(st):
    cs = dig(st, "GeoInfo", "Coordinates") or []
    if isinstance(cs, dict):
        cs = [cs]
    cs = sorted(cs, key=lambda c: c.get("CoordinateName") != "WGS84")  # WGS84 優先
    for c in cs:
        lat, lon = num(c.get("StationLatitude")), num(c.get("StationLongitude"))
        if lat and lon:
            return lat, lon
    return None


def km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (*a, *b))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))


def base_station(st):
    c = coords(st)
    if not c:
        return None
    return {
        "id": st.get("StationId"), "name": st.get("StationName"),
        "county": dig(st, "GeoInfo", "CountyName"), "town": dig(st, "GeoInfo", "TownName"),
        "lat": round(c[0], 5), "lon": round(c[1], 5), "km": round(km(HOME, c), 1),
        "time": dig(st, "ObsTime", "DateTime"),
    }


def weather_stations(records_list):
    """合併 O-A0001（逐時）與 O-A0003（10分鐘）；同站取觀測時間較新者。"""
    out = {}
    for records in records_list:
        for st in records.get("Station", []):
            s = base_station(st)
            if not s:
                continue
            w = st.get("WeatherElement") or {}
            wx = w.get("Weather")
            wd = num(w.get("WindDirection"))
            s.update({
                "wx": None if wx in (None, "", "X", "-99") else wx,
                "temp": num(w.get("AirTemperature")),
                "rh": num(w.get("RelativeHumidity")),
                "pres": num(w.get("AirPressure")),
                "wind": num(w.get("WindSpeed")),
                "wdir": None if wd is None or wd < 0 else wd,
                "gust": num(dig(w, "GustInfo", "PeakGustSpeed")),
                "today": rain(dig(w, "Now", "Precipitation")),
            })
            for k in ("wind", "gust", "rh"):
                if s[k] is not None and s[k] < 0:
                    s[k] = None
            old = out.get(s["id"])
            if not old or (s["time"] or "") >= (old["time"] or ""):
                out[s["id"]] = s
    return list(out.values())


RAIN_KEYS = {"today": "Now", "m10": "Past10Min", "h1": "Past1hr", "h3": "Past3hr",
             "h6": "Past6Hr", "h12": "Past12hr", "h24": "Past24hr"}


def rain_stations(records):
    out = []
    for st in records.get("Station", []):
        s = base_station(st)
        if not s:
            continue
        el = {k.lower(): v for k, v in (st.get("RainfallElement") or {}).items()}  # 欄位大小寫不一
        for key, field in RAIN_KEYS.items():
            s[key] = rain(dig(el.get(field.lower()), "Precipitation"))
        out.append(s)
    return out


def elements(loc):
    """一個鄉鎮 → {element: [{t, end, <欄位>}]}。"""
    out = {}
    for el in loc.get("WeatherElement", []):
        rows = []
        for t in el.get("Time", []):
            row = {"t": t.get("DataTime") or t.get("StartTime"), "end": t.get("EndTime")}
            for ev in t.get("ElementValue", []):
                for k, v in ev.items():
                    row[k] = None if v in ("", " ", "-", "-99", None) else v
            rows.append(row)
        out[el.get("ElementName")] = rows
    return out


def town_forecast(records):
    """回傳竹東鎮的 elements()。"""
    for group in records.get("Locations", []):
        for loc in group.get("Location", []):
            if loc.get("LocationName") != TOWN:
                continue
            found = elements(loc)
            if not found:
                raise ValueError("預報沒有任何要素")
            return found
    raise ValueError("找不到竹東鎮")


def fix_point(f, forecast=False):
    """颱風定位點；欄位名在官方文件與實際回應間可能不同，逐一嘗試。"""
    lat, lon = num(f.get("CoordinateLatitude")), num(f.get("CoordinateLongitude"))
    if lat is None or lon is None:
        return None
    t = f.get("DateTime")
    hour = f.get("ForecastHour") or f.get("ForecastHr") or f.get("Tau")
    if forecast and not t:
        base = f.get("InitialTime") or f.get("InitTime")
        if base and num(hour) is not None:
            t = (datetime.fromisoformat(base) + timedelta(hours=num(hour))).isoformat()

    def radius(*names):
        for n in names:
            v = f.get(n)
            if isinstance(v, dict):
                v = v.get("Radius")
            if num(v) is not None and num(v) > 0:
                return num(v)
        return None

    return {"time": t, "lat": lat, "lon": lon, "wind": num(f.get("MaxWindSpeed")), "gust": num(f.get("MaxGustSpeed")),
            "pres": num(f.get("Pressure")), "r15": radius("Circle15ms", "CircleOf15Ms", "C15ms"),
            "r70": radius("Radius70PercentProbability", "Radius70percentProbability")}


def typhoons(records):
    """沒有熱帶氣旋時回 {"list": []}；結構不認得就丟錯，不能當成沒颱風。"""
    root = records.get("TropicalCyclones", records.get("tropicalCyclones"))
    if not isinstance(root, dict):
        raise ValueError("颱風資料結構不認得")
    out = []
    for c in root.get("TropicalCyclone") or []:
        past = [p for p in (fix_point(f) for f in dig(c, "AnalysisData", "Fix") or []) if p]
        future = [p for p in (fix_point(f, True) for f in dig(c, "ForecastData", "Fix") or []) if p]
        if not past:
            raise ValueError("颱風沒有定位點")
        out.append({"name": c.get("CwaTyphoonName") or c.get("TyphoonName") or "熱帶性低氣壓",
                    "past": past, "future": future})
    return {"list": out}


def section(fn):
    try:
        data = fn()
        if not data:
            raise ValueError("資料是空的")
        return {"ok": True, "fetched": now(), "data": data}
    except Exception as e:
        msg = str(e) if isinstance(e, (RuntimeError, ValueError)) else type(e).__name__
        return {"ok": False, "fetched": now(), "error": msg, "data": None}


FILEAPI = "https://opendata.cwa.gov.tw/fileapi/v1/opendataapi/"
# 定量降水預報圖（QPF）。每筆：{"dataset": File API 資料集, "label": 顯示時段, "group": "12h" 或 "6h"}。
# 已確認（2026-12-11 實測線上 typhoon.json，12h 四張皆正常）：F-C0035-015/017/023/024。
# 未確認：逐 6 小時 8 張的 F-C0035-xxx 編號。無金鑰環境下 File API 一律回 401，
# 氣象署資料集說明頁又是 JS 渲染、抓不到描述，所以無法在這裡憑空填寫。
# 正確做法：到 GitHub Actions 手動跑 workflow_dispatch probe:true（見 README / CLAUDE_PROMPT.md），
# 用 scripts/probe.py 掃描 F-C0035-001..030 的 datasetDescription，確認後再填入 QPF_MAPS_6H。
# 填寫格式範例（僅供格式參考，編號未確認、不要直接啟用）：
#   {"dataset": "F-C0035-???", "label": "0–6 小時", "group": "6h"},
#   {"dataset": "F-C0035-???", "label": "6–12 小時", "group": "6h"}, ... 依此類推到 "42–48 小時"。
QPF_MAPS_12H = [
    {"dataset": "F-C0035-015", "label": "0–12 小時", "group": "12h"},
    {"dataset": "F-C0035-017", "label": "12–24 小時", "group": "12h"},
    {"dataset": "F-C0035-023", "label": "24–36 小時", "group": "12h"},
    {"dataset": "F-C0035-024", "label": "36–48 小時", "group": "12h"},
]
# 逐 6 小時：編號未確認前保持空清單，qpf_maps() 會自動只跑已確認的 12h 四張。
QPF_MAPS_6H = []
# 依賴舊寫法的程式／測試若直接讀 QPF_MAPS，仍拿到 (dataset, label) 形式的 12h 清單。
QPF_MAPS = [(m["dataset"], m["label"]) for m in QPF_MAPS_12H]
IMAGE_TYPES = ((b"\x89PNG", "png"), (b"\xff\xd8\xff", "jpg"), (b"GIF8", "gif"))


def download(url, timeout=15):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.read()
    except Exception as e:               # 不可印出 url（含授權碼）
        raise RuntimeError(f"下載失敗 {getattr(e, 'code', type(e).__name__)}")


def qpf_maps(key, outdir, get=download, budget=60, clock=time.monotonic):
    """下載預報圖到 outdir/qpf/。單張失敗不影響其他張；全部失敗才丟錯。總時間有上限，避免拖住通知。"""
    start, out, errs = clock(), [], []
    os.makedirs(os.path.join(outdir, "qpf"), exist_ok=True)
    q = urllib.parse.urlencode({"Authorization": key, "downloadType": "WEB", "format": "JSON"})
    # 12h 在前、6h 在後：已上線的 qpf/0.png..3.png 檔名與順序不變，舊前端／舊測試不受影響。
    all_maps = [{"dataset": m["dataset"], "label": m["label"], "group": m.get("group", "12h")}
                for m in QPF_MAPS_12H + QPF_MAPS_6H]
    for i, entry in enumerate(all_maps):
        dataset, label, group = entry["dataset"], entry["label"], entry["group"]
        try:
            if clock() - start > budget:
                raise RuntimeError("超過時間上限")
            meta = get(FILEAPI + dataset + "?" + q).decode("utf-8-sig", "replace")
            m = re.search(r'(?:ProductURL|uri)["\']?\s*[>:]\s*["\']?(https?:[^"\'<\s]+)', meta, re.I)
            if not m:
                raise ValueError("找不到圖檔網址")
            # 只印時間欄位（公開資訊），用來確認實際格式
            print(dataset, "時間欄位", re.findall(r'["<](\w*(?:Time|Date|sent)\w*)["]?\s*[>:]\s*["]?(\d{4}-\d\d-\d\d[T ][\d:+.\-Z]+)', meta, re.I)[:8])
            body = get(m.group(1).replace("\\/", "/"))
            ext = next((x for magic, x in IMAGE_TYPES if body.startswith(magic)), None)
            if not ext:
                raise ValueError("下載到的不是圖片")
            name = f"qpf/{i}.{ext}"
            with open(os.path.join(outdir, name), "wb") as f:
                f.write(body)
            t = re.search(r'(?:IssueTime|DateTime|StartTime|sent)["\']?\s*[>:]\s*["\']?(\d{4}-\d\d-\d\d[T ]\d\d:\d\d(?::\d\d)?(?:\+\d\d:\d\d)?)', meta, re.I)
            out.append({"label": label, "file": name, "issued": t.group(1) if t else None, "group": group})
        except Exception as e:
            errs.append(f"{label} {e}")
            print(f"預報圖 {dataset} 失敗：{e}")
    if not out:
        raise RuntimeError("；".join(errs))
    return out


def build(fetch):
    """fetch(dataset, params) → records。分段處理，一段失敗不影響其他段。"""
    def stations():
        got, errs = [], []
        for ds in ("O-A0001-001", "O-A0003-001"):
            try:
                got.append(fetch(ds, None))
            except Exception as e:
                errs.append(f"{ds} {e}")
        if not got:
            raise RuntimeError("；".join(errs))
        return weather_stations(got)

    return {
        "obs.json": {
            "weather": section(stations),
            "rain": section(lambda: rain_stations(fetch("O-A0002-001", None))),
        },
        "typhoon.json": {
            "typhoon": section(lambda: typhoons(fetch("W-C0034-005", None))),
        },
        "forecast.json": {
            "town": TOWN,
            "hourly": section(lambda: town_forecast(fetch("F-D0047-009", {"LocationName": TOWN}))),
            "weekly": section(lambda: town_forecast(fetch("F-D0047-011", {"LocationName": TOWN}))),
        },
    }


def main(outdir="site/data"):
    key = os.environ.get("CWA_API_KEY", "").strip()
    if not key:
        sys.exit("缺少環境變數 CWA_API_KEY（請設在 GitHub 的 Actions secrets）")
    files = build(lambda ds, p: get(ds, key, p))
    os.makedirs(outdir, exist_ok=True)
    ok = total = 0
    if any(v["ok"] for p in files.values() for v in p.values() if isinstance(v, dict)):
        files["typhoon.json"]["maps"] = section(lambda: qpf_maps(key, outdir))
    for name, payload in files.items():
        for sec, v in payload.items():
            if isinstance(v, dict):
                total += 1
                ok += v["ok"]
                n = len(v["data"]) if v["ok"] else v["error"]
                print(f"{name} {sec}: {'OK' if v['ok'] else '失敗'} {n}")
        payload["built"] = now()
        with open(os.path.join(outdir, name), "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
    if ok == 0:
        sys.exit("全部抓取失敗，不部署（保留上一版）")


if __name__ == "__main__":
    main(*sys.argv[1:])
