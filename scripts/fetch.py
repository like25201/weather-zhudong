#!/usr/bin/env python3
"""抓氣象署開放資料，整理成網頁用的小型 JSON。授權碼只讀環境變數 CWA_API_KEY。"""
import email.utils
from concurrent.futures import ThreadPoolExecutor
import json, math, os, re, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

BASE = "https://opendata.cwa.gov.tw/api/v1/rest/datastore/"
TPE = timezone(timedelta(hours=8))
TOWN = "竹東鎮"
TAIPEI_TOWN = "中正區"      # 冷空氣分級的「台北」＝臺北市中正區預報（臺北測站所在區）
HOME = (24.736, 121.090)  # 竹東鎮中心概略座標


def now():
    return datetime.now(TPE).isoformat(timespec="seconds")


def get(dataset, key, params=None, timeout=25, tries=2):  # 修正包：單源逾時縮短＋平行抓取，慢源不拖垮整輪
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


def town_forecast(records, town=None):
    """回傳指定鄉鎮（預設竹東鎮）的 elements()。"""
    town = town or TOWN
    for group in records.get("Locations", []):
        for loc in group.get("Location", []):
            if loc.get("LocationName") != town:
                continue
            found = elements(loc)
            if not found:
                raise ValueError("預報沒有任何要素")
            return found
    raise ValueError(f"找不到{town}")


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


def section(fn, dataset=None):
    """dataset: 該段用的氣象署資料集編號（例如 F-D0047-009）。有給就寫入 "id"，
    前端顯示的是回傳值本身，不再靠寫死字串假裝。"""
    try:
        data = fn()
        if not data:
            raise ValueError("資料是空的")
        out = {"ok": True, "fetched": now(), "data": data}
        if dataset:
            out["id"] = dataset
        return out
    except Exception as e:
        msg = str(e) if isinstance(e, (RuntimeError, ValueError)) else type(e).__name__
        out = {"ok": False, "fetched": now(), "error": msg, "data": None}
        if dataset:
            out["id"] = dataset
        return out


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
# B 方案（2026-12-11，Liu 選定）：A 診斷確認失敗後，6h 改走網站公開圖，
# 見下方 QPF_PUBLIC_6H / qpf_public_6h()；QPF_MAPS_6H 仍保持 []，
# 絕對不要把 F-C0035-006–013（只是 230×185 縮圖）填進來。
QPF_MAPS_6H = []
# B 方案：逐 6 小時圖的網站公開圖（不是 File API）。
# A 診斷已確認失敗（2026-12-11，update-weather #471）：F-C0035-006–013 只是
# 230×185 小縮圖，1245×1500 的只有 015/017/023/024（現用 12h）；
# 6h 圖未放進氣象署開放資料介面，只有網站公開圖。
# 公開圖 2026-12-11 實測 HEAD 200：QPF_ChFcstPrecip_6_06.png … _6_48.png。
# 風險：氣象署提醒網站檔案位置可能異動、不建議連結特定檔案；所以只在 Actions
# 下載後存成站內檔案（qpf/6h-0.png..7.png），前端永遠不 hotlink；單張失敗只跳過
# 該張，全部失敗回 []，絕不擋部署。授權：氣象署政府網站資料開放宣告
# （無償、非專屬、可再授權，重製／改作／公開傳輸須註明出處）；站內圖檔與併圖
# 頁腳皆標「資料來源：中央氣象署」。
QPF_PUBLIC_6H_URL = "https://www.cwa.gov.tw/Data/fcst_img/QPF_ChFcstPrecip_6_{h:02d}.png"
QPF_PUBLIC_6H = [
    {"hour": h, "label": f"{h - 6}–{h} 小時", "group": "6h", "source": "public"}
    for h in range(6, 49, 6)
]
# 1245×1500 的 QPF PNG 遠大於此；230×185 縮圖會被擋下（見 qpf_public_6h）。
QPF_PUBLIC_6H_MIN_BYTES = 20_000
# 依賴舊寫法的程式／測試若直接讀 QPF_MAPS，仍拿到 (dataset, label) 形式的 12h 清單。
QPF_MAPS = [(m["dataset"], m["label"]) for m in QPF_MAPS_12H]
IMAGE_TYPES = ((b"\x89PNG", "png"), (b"\xff\xd8\xff", "jpg"), (b"GIF8", "gif"))


def download(url, timeout=20, tries=2):
    # 氣象署慢速曾多次拖垮整輪（2026-12-12~14）：重試+退避，單次逾時放寬。
    err = "未知錯誤"
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=timeout) as r:
                return r.read()
        except Exception as e:               # 不可印出 url（含授權碼）
            err = f"下載失敗 {getattr(e, 'code', type(e).__name__)}"
        if attempt + 1 < tries:
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(err)


# 公開圖新舊上限（小時）：氣象署 QPF 一天發布 4 次，超過 12 小時沒更新就是舊檔。
# 實證（2026-12-11，Liu 截圖）：網站上的 3h 公開圖印著發布時間 2026/10/24 17:30，
# 警報期後舊檔一直留在伺服器上；只驗 PNG 與大小攔不到這種舊圖，一定要看時間。
PUBLIC_MAX_AGE_HOURS = 12


def download_meta(url, timeout=20, tries=2):
    """下載並回傳 (body, last_modified)。last_modified 是 aware datetime，
    伺服器沒給或解析失敗就是 None（呼叫端當成無法驗證新舊處理）。"""
    err = "未知錯誤"
    for attempt in range(tries):
      try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            dt = None
            lm = r.headers.get("Last-Modified")
            if lm:
                try:
                    dt = email.utils.parsedate_to_datetime(lm)
                except (TypeError, ValueError):
                    dt = None
            return r.read(), dt
      except Exception as e:               # 不可印出 url（含授權碼）
        err = f"下載失敗 {getattr(e, 'code', type(e).__name__)}"
      if attempt + 1 < tries:
        time.sleep(2 * (attempt + 1))
    raise RuntimeError(err)


def _safe(fn, arg):
    try:
        return fn(arg)
    except Exception as e:
        return e


def _public_result(result):
    """假 get 可能回 bytes（舊寫法）或 (bytes, last_modified)；統一成 (body, lastmod)。"""
    if isinstance(result, tuple):
        body, lm = result
        return body, lm
    return result, None


def _qpf_public(outdir, entries, url_template, prefix, min_bytes, get, budget, clock, now_fn):
    """網站公開 QPF 圖共用下載邏輯（6h 與 3h 皆用此函式）。
    單張失敗只跳過該張；全部失敗回 []（不丟例外、不擋部署）。
    每張驗 PNG magic、檔案不得小於 min_bytes，並且驗 Last-Modified 新舊：
    超過 PUBLIC_MAX_AGE_HOURS 就視為警報期後未更新的舊檔，跳過該張並刪掉
    站內可能殘留的舊檔；新鮮的圖把 Last-Modified 寫成 issued（+08:00），
    前端既有的 24 小時過濾才攔得到。沒有 Last-Modified 就接受並印警告
    （沿用舊行為，不因伺服器少給一個標頭就整組停擺）。"""
    start, out, errs = clock(), [], []
    os.makedirs(os.path.join(outdir, "qpf"), exist_ok=True)
    now = now_fn()
    # 修正包：同組公開圖平行下載（原本逐張串行，氣象署慢時整組拖數分鐘）
    def _fetch_one(entry):
        url = url_template.format(h=entry["hour"]) + "?T=" + str(int(time.time()))
        return _public_result(get(url))
    with ThreadPoolExecutor(max_workers=8) as ex:
        prefetched = list(ex.map(lambda e: _safe(_fetch_one, e), entries))
    for i, entry in enumerate(entries):
        hour, label = entry["hour"], entry["label"]
        name = f"qpf/{prefix}-{i}.png"
        try:
            if clock() - start > budget:
                raise RuntimeError("超過時間上限")
            got = prefetched[i]
            if isinstance(got, Exception):
                raise got
            body, lastmod = got
            if not body.startswith(b"\x89PNG"):
                raise ValueError("下載到的不是 PNG")
            if len(body) < min_bytes:
                raise ValueError(f"檔案過小（{len(body)} bytes），疑似縮圖而非 1245×1500 預報圖")
            issued = None
            if lastmod is not None:
                if lastmod.tzinfo is None:
                    lastmod = lastmod.replace(tzinfo=timezone.utc)
                age_h = (now - lastmod).total_seconds() / 3600
                if age_h > PUBLIC_MAX_AGE_HOURS:
                    print(f"公開圖 {label} 過舊跳過：Last-Modified {lastmod.isoformat()}，距今 {age_h:.1f} 小時")
                    errs.append(f"{label} 過舊跳過")
                    try:
                        os.remove(os.path.join(outdir, name))
                    except OSError:
                        pass
                    continue
                issued = lastmod.astimezone(TPE).isoformat(timespec="seconds")
            else:
                print(f"公開圖 {label} 無 Last-Modified，無法驗證新舊，沿用舊行為")
            with open(os.path.join(outdir, name), "wb") as f:
                f.write(body)
            out.append({"label": label, "file": name, "issued": issued,
                        "group": entry["group"], "source": "public"})
        except Exception as e:
            errs.append(f"{label} {e}")
            print(f"公開圖 {label} 失敗：{e}")
    if errs:
        print("公開圖部分失敗：", "；".join(errs))
    return out


def qpf_maps(key, outdir, get=download, budget=60, clock=time.monotonic):
    """下載預報圖到 outdir/qpf/。單張失敗不影響其他張；全部失敗才丟錯。總時間有上限，避免拖住通知。"""
    start, out, errs = clock(), [], []
    os.makedirs(os.path.join(outdir, "qpf"), exist_ok=True)
    q = urllib.parse.urlencode({"Authorization": key, "downloadType": "WEB", "format": "JSON"})
    # 12h 在前、6h 在後：已上線的 qpf/0.png..3.png 檔名與順序不變，舊前端／舊測試不受影響。
    all_maps = [{"dataset": m["dataset"], "label": m["label"], "group": m.get("group", "12h"),
                 "source": "fileapi"}
                for m in QPF_MAPS_12H + QPF_MAPS_6H]
    def _meta(entry):
        return get(FILEAPI + entry["dataset"] + "?" + q).decode("utf-8-sig", "replace")
    with ThreadPoolExecutor(max_workers=4) as ex:
        metas = list(ex.map(lambda e: _safe(_meta, e), all_maps))
    for i, entry in enumerate(all_maps):
        dataset, label, group = entry["dataset"], entry["label"], entry["group"]
        try:
            if clock() - start > budget:
                raise RuntimeError("超過時間上限")
            if isinstance(metas[i], Exception):
                raise metas[i]
            meta = metas[i]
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
            out.append({"label": label, "file": name, "issued": t.group(1) if t else None,
                        "group": group, "source": "fileapi"})
        except Exception as e:
            errs.append(f"{label} {e}")
            print(f"預報圖 {dataset} 失敗：{e}")
    if not out:
        raise RuntimeError("；".join(errs))
    return out


def qpf_public_6h(outdir, get=download_meta, budget=60, clock=time.monotonic, now_fn=None):
    """B 方案：下載氣象署網站公開 6h QPF 圖到 outdir/qpf/6h-{i}.png（i=0..7，
    與 File API 的 qpf/0.png..3.png 檔名不同，不會互蓋）。
    單張失敗只跳過該張；全部失敗回 []（不丟例外、不擋部署）。
    每張驗 PNG magic、檔案不得小於 QPF_PUBLIC_6H_MIN_BYTES，並且驗
    Last-Modified 新舊（超過 PUBLIC_MAX_AGE_HOURS 就跳過，見 _qpf_public）。
    get 可換假函式（測試用）：回 bytes 或 (bytes, last_modified) 皆可；
    now_fn 可換固定時間（測試用），預設為現在 UTC。"""
    return _qpf_public(outdir, QPF_PUBLIC_6H, QPF_PUBLIC_6H_URL, "6h",
                       QPF_PUBLIC_6H_MIN_BYTES, get, budget, clock,
                       now_fn or (lambda: datetime.now(timezone.utc)))


# P2-2：逐 3 小時 QPF（僅颱風／大規模豪雨期間才有，見 QPF 產品說明 6-2-3）。
# 與 B 方案 6h 相同機制：氣象署 QPF 頁 JS 的公開圖樣式
#   QPF_ChFcstPrecip_3_03.png … _3_12.png，抓取加 ?T= 快取參數，
# Actions 下載後存成站內檔案，前端永不 hotlink。
# 驗證狀態（2026-12-11，更正）：3h 檔案平日確實存在，但那是警報期後未更新的
# 舊檔——Liu 截圖證實圖內印著發布時間 2026/10/24 17:30。舊版只驗 PNG 與大小，
# 攔不到這種舊圖；本次修正改驗 Last-Modified（見 _qpf_public），過舊就整組
# 靜默回 []，12h／6h 完全不受影響；警報期間氣象署更新檔案後，該組自動重新出現。
QPF_PUBLIC_3H_URL = "https://www.cwa.gov.tw/Data/fcst_img/QPF_ChFcstPrecip_3_{h:02d}.png"
QPF_PUBLIC_3H = [
    {"hour": h, "label": f"{h - 3}–{h} 小時", "group": "3h", "source": "public"}
    for h in range(3, 13, 3)
]
# 與 6h 同一門檻：1245×1500 的 QPF PNG 遠大於此，小縮圖會被擋下。
QPF_PUBLIC_3H_MIN_BYTES = QPF_PUBLIC_6H_MIN_BYTES


def qpf_public_3h(outdir, get=download_meta, budget=60, clock=time.monotonic, now_fn=None):
    """P2-2：下載氣象署網站公開 3h QPF 圖到 outdir/qpf/3h-{i}.png（i=0..3，
    與 qpf/0.png..3.png、qpf/6h-*.png 檔名都不同，不會互蓋）。
    單張失敗只跳過該張；全部失敗回 []（不丟例外、不擋部署）。
    每張驗 PNG magic、檔案不得小於 QPF_PUBLIC_3H_MIN_BYTES，並且驗
    Last-Modified 新舊（見 _qpf_public）。
    更正（2026-12-11）：3h 圖不是「平日也有發布」——檔案平日確實存在，
    但那是警報期後未更新的舊檔（實證：2026/10/24 17:30 的報別還掛在站上），
    所以過舊的整組跳過、前端不顯示，才是正確行為；警報期間氣象署更新後，
    該組會自動重新出現。"""
    return _qpf_public(outdir, QPF_PUBLIC_3H, QPF_PUBLIC_3H_URL, "3h",
                       QPF_PUBLIC_3H_MIN_BYTES, get, budget, clock,
                       now_fn or (lambda: datetime.now(timezone.utc)))


def _fresh_data(sec):
    """台北預報段落：本輪抓到（ok 且不是沿用舊資料）才用；舊資料不拿來定冷空氣等級。"""
    if isinstance(sec, dict) and sec.get("ok") and not sec.get("stale"):
        return sec.get("data")
    return None


def town_insights(weekly, hourly=None, taipei_weekly=None, word=None, night_rain=None):
    """竹東一句話結論＋提前預警（規則式，insights.py）。估不到回空 dict，不擋部署。"""
    import insights
    days = insights.daily_series(weekly)
    if not days:
        return {}
    today = days[0]
    regs = [{"name": "竹、苗", "lo": None if today["lo"] is None else round(today["lo"]),
             "hi": None if today["hi"] is None else round(today["hi"]),
             "pops": [None if today["pop"] is None else round(today["pop"])],
             "wx": today["wx"], "rh": today["rh"]}]
    if night_rain is not None:
        regs[0]["night_rain"] = night_rain
    tomorrow = None
    if len(days) > 1 and days[1]["hi"] is not None:
        tomorrow = [{"name": "竹、苗", "lo": round(days[1]["lo"] or 0), "hi": round(days[1]["hi"]),
                     "pops": [], "wx": days[1]["wx"]}]
    # 鄉鎮一週降雨機率缺值日（如 12/20）先以鄉鎮 3 日逐 3 小時機率回退；
    # 早報推播另以縣市（竹苗）機率回退（morning.build），兩處都不漏降雨提醒。
    fallback = {}
    for r in (hourly or {}).get("3小時降雨機率", []):
        v = insights._num(r.get("ProbabilityOfPrecipitation"))
        if v is not None and r.get("t"):
            fallback[r["t"][:10]] = max(v, fallback.get(r["t"][:10], 0))
    tp = insights.taipei_lows(taipei_weekly) if taipei_weekly else {}
    warn = insights.early_warning(days, county_pops=fallback, taipei=tp)
    slots = []
    for name, a, b in (("清晨", 0, 6), ("上午", 6, 12), ("下午", 12, 18), ("晚上", 18, 24)):
        got = [insights._num(r.get("ProbabilityOfPrecipitation")) for r in (hourly or {}).get("3小時降雨機率", [])
               if (r.get("t") or "").startswith(today["date"]) and a <= int(r["t"][11:13]) < b]
        slots.append((name, max((v for v in got if v is not None), default=None)))
    return {"headline": insights.headline(regs, tomorrow, scope="竹東", days=days, today_iso=today["date"], taipei=tp, slots=slots, word=word),
            "warning": warn["text"] if warn else None,
            "warning_items": warn["items"] if warn else [],
            "days": [{**d, "wx": d["wx"][:2]} for d in days[:7]]}


def build(fetch):
    """fetch(dataset, params) → records。修正包：各資料來源平行抓取，
    單一來源逾時/失敗只讓該段降級，不拖垮整輪（2026-12-15 凌晨三輪
    串行抓取逾時 8 分鐘的教訓）。"""
    def stations():
        with ThreadPoolExecutor(max_workers=2) as ex:
            results = list(ex.map(lambda ds: _safe(lambda d: fetch(d, None), ds),
                                  ("O-A0001-001", "O-A0003-001")))
        got = [r for r in results if not isinstance(r, Exception)]
        if not got:
            raise RuntimeError("；".join(str(r) for r in results))
        return weather_stations(got)

    jobs = {
        ("obs.json", "weather"): (stations, None),
        ("obs.json", "rain"): (lambda: rain_stations(fetch("O-A0002-001", None)), None),
        ("typhoon.json", "typhoon"): (lambda: typhoons(fetch("W-C0034-005", None)), None),
        ("forecast.json", "hourly"): (lambda: town_forecast(fetch("F-D0047-009", {"LocationName": TOWN})), "F-D0047-009"),
        ("forecast.json", "weekly"): (lambda: town_forecast(fetch("F-D0047-011", {"LocationName": TOWN})), "F-D0047-011"),
        # 冷空氣分級用：臺北市（F-D0047-063 一週）中正區（臺北測站所在區）預報低溫；抓不到只少分級，不擋部署
        ("forecast.json", "taipei"): (lambda: town_forecast(fetch("F-D0047-063", {"LocationName": TAIPEI_TOWN}), TAIPEI_TOWN), "F-D0047-063"),
    }
    with ThreadPoolExecutor(max_workers=6) as ex:
        done = dict(zip(jobs, ex.map(lambda j: section(j[0], j[1]), jobs.values())))
    return {
        "obs.json": {"weather": done[("obs.json", "weather")], "rain": done[("obs.json", "rain")]},
        "typhoon.json": {"typhoon": done[("typhoon.json", "typhoon")]},
        "forecast.json": {"town": TOWN, "hourly": done[("forecast.json", "hourly")],
                          "weekly": done[("forecast.json", "weekly")],
                          "taipei": done[("forecast.json", "taipei")]},
    }


CORE_SECTIONS = (("obs.json", "weather"), ("obs.json", "rain"),
                 ("forecast.json", "hourly"), ("forecast.json", "weekly"))


def merge_old(files, prevdir):
    """修正包降級：本輪失敗的段落沿用上一輪舊資料，標 stale=True 並保留
    原 fetched 時間與本輪 error，前端據此顯示過舊警示。回傳沿用段落數。"""
    used = 0
    if not prevdir:
        return used
    for name, payload in files.items():
        try:
            with open(os.path.join(prevdir, name), encoding="utf-8") as f:
                old = json.load(f)
        except Exception:
            continue
        for sec, v in payload.items():
            if isinstance(v, dict) and not v.get("ok"):
                ov = old.get(sec)
                if isinstance(ov, dict) and ov.get("ok") and ov.get("data") is not None:
                    payload[sec] = {**ov, "stale": True, "error": v.get("error")}
                    used += 1
    return used


def carry_cold(files, prevdir):
    """把上一輪仍接得上的低溫時段併進本輪 hourly["earlier"]（持續時間判讀要看整段）。"""
    sec = files["forecast.json"].get("hourly")
    if not prevdir or not sec or not sec.get("ok") or sec.get("stale"):
        return                                  # 沿用的舊段本來就帶著 earlier
    try:
        with open(os.path.join(prevdir, "forecast.json"), encoding="utf-8") as f:
            old = json.load(f)["hourly"]
    except Exception:
        return
    import insights
    earlier = insights.cold_history(old, sec)
    if earlier:
        sec["earlier"] = earlier


def main(outdir="site/data", prevdir=None):
    key = os.environ.get("CWA_API_KEY", "").strip()
    if not key:
        sys.exit("缺少環境變數 CWA_API_KEY（請設在 GitHub 的 Actions secrets）")
    files = build(lambda ds, p: get(ds, key, p))
    # 一句話結論：直接用已抓到的一週預報算，不多打一次 API；失敗只少一張卡。
    weekly_sec = files["forecast.json"].get("weekly") or {}
    files["forecast.json"]["insights"] = (
        section(lambda: town_insights(weekly_sec["data"], (files["forecast.json"].get("hourly") or {}).get("data"), _fresh_data(files["forecast.json"].get("taipei")))) if weekly_sec.get("ok")
        else {"ok": False, "fetched": now(), "error": "一週預報失敗", "data": None})
    os.makedirs(outdir, exist_ok=True)
    ok = total = 0
    if any(v["ok"] for p in files.values() for v in p.values() if isinstance(v, dict)):
        # 修正包：12h/6h/3h 三組圖平行下載，不再串行等氣象署
        with ThreadPoolExecutor(max_workers=3) as ex:
            f_maps = ex.submit(section, lambda: qpf_maps(key, outdir))
            f_6h = ex.submit(_safe, lambda _: qpf_public_6h(outdir), None)
            f_3h = ex.submit(_safe, lambda _: qpf_public_3h(outdir), None)
            files["typhoon.json"]["maps"] = f_maps.result()
            _pub = {"6h": f_6h.result(), "3h": f_3h.result()}
    else:
        _pub = {}
    maps_sec = files["typhoon.json"].get("maps") or {}
    if maps_sec.get("ok"):
        # B：12h（File API）之後，再抓網站公開 6h 圖併進同一份 maps（12h 在前、6h 在後），
        # 再跑 P1-1 併圖：8 張齊全就自動多出 composite-6h-0-24.png / composite-6h-24-48.png，
        # 缺圖就按組跳過。公開圖全失敗回 []，不影響 12h；maps 本段失敗時不呼叫（維持舊行為）。
        got6 = _pub.get("6h")
        if isinstance(got6, list):
            maps_sec["data"] = list(maps_sec.get("data") or []) + got6
        else:
            print("公開 6h 圖跳過：", type(got6).__name__)
        # P2-2：再併入公開 3h 圖（平日不存在 → 回 []，什麼都不變；警報期間有圖
        # 才出現在 maps 末尾，前端 qchips3 與 composite-3h.png 才出現）。
        got3 = _pub.get("3h")
        if isinstance(got3, list):
            maps_sec["data"] = list(maps_sec.get("data") or []) + got3
        else:
            print("公開 3h 圖跳過：", type(got3).__name__)
    # P1-1 併圖：有 12h 四張就產 composite-12h.png；6h 缺圖就跳過不報錯。
    # 併圖失敗（缺 Pillow、缺圖、讀圖失敗）絕不擋部署。
    if maps_sec.get("ok"):
        try:
            import composite
            comps = composite.build_composites(outdir, maps_sec.get("data") or [])
            files["typhoon.json"]["composites"] = {"ok": True, "fetched": now(), "data": comps}
        except Exception as e:
            print("併圖跳過：", type(e).__name__)
            files["typhoon.json"]["composites"] = {"ok": False, "fetched": now(), "error": type(e).__name__, "data": []}
    else:
        files["typhoon.json"]["composites"] = {"ok": False, "fetched": now(), "error": "無降雨預報圖", "data": []}
    stale_used = merge_old(files, prevdir)
    carry_cold(files, prevdir)
    if stale_used and prevdir and os.path.isdir(os.path.join(prevdir, "qpf")):
        # 沿用舊 maps/composites 時，圖檔也要跟著進站，否則標籤在、圖 404
        import shutil
        os.makedirs(os.path.join(outdir, "qpf"), exist_ok=True)
        for fn in os.listdir(os.path.join(prevdir, "qpf")):
            src = os.path.join(prevdir, "qpf", fn)
            dst = os.path.join(outdir, "qpf", fn)
            if os.path.isfile(src) and not os.path.exists(dst):
                shutil.copyfile(src, dst)
    if stale_used:
        print(f"降級沿用舊資料 {stale_used} 段（已標 stale）")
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
    core_fresh = [files[n][s_].get("ok") and not files[n][s_].get("stale") for n, s_ in CORE_SECTIONS]
    degraded = not all(core_fresh)
    gh_out = os.environ.get("GITHUB_OUTPUT")
    if gh_out:
        try:
            with open(gh_out, "a", encoding="utf-8") as f:
                f.write(f"degraded={'true' if degraded else 'false'}\n")
        except OSError:
            pass
    # 守衛只在核心資料全滅且無舊資料可沿用時擋部署；部分失敗照常部署降級版
    if not any(core_fresh) and not stale_used:
        sys.exit("核心資料全滅且無舊資料，不部署（保留上一版）")


if __name__ == "__main__":
    main(*sys.argv[1:])
