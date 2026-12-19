#!/usr/bin/env python3
"""雷達回波格點、1 小時降雨預報、回放圖；並呼叫快下雨通知。
用法: python scripts/radar.py <輸出目錄> <通知狀態檔>"""
import json, math, os, re, sys, urllib.parse, urllib.request
from datetime import datetime

import accuracy
import fetch
import heavyrain
import notify
import nowcast

FILEAPI = "https://opendata.cwa.gov.tw/fileapi/v1/opendataapi/"
RADIUS_KM = 10          # 通知範圍
WIDE_KM = 20            # 外圍範圍：雨區還在外圈時提前抓（2026-12-20）
TOWN_KM = 3             # 首頁「竹東會不會下雨」取樣範圍
MAP_KM = 80             # 網頁地圖顯示預報雨區的範圍
STALE_MIN = 40          # 超過就視為沒資料
NOTIFY_TIMEOUT = 30     # 通知階段單檔下載上限（秒）
FRAMES = 12             # 回放張數（10 分鐘一張）
# 格點是 TWD67，轉 WGS84 的平均偏移
DLON, DLAT = 0.0081, -0.0018


def download(url, timeout=90):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.read()
    except Exception as e:               # 不可印出 url（可能含授權碼）
        raise RuntimeError(f"下載失敗 {getattr(e, 'code', type(e).__name__)}")


def file_text(dataset, key, timeout=90, tries=1):
    q = urllib.parse.urlencode({"Authorization": key, "downloadType": "WEB", "format": "JSON"})
    for n in range(tries):
        try:
            return download(FILEAPI + dataset + "?" + q, timeout).decode("utf-8-sig", "replace")
        except RuntimeError as e:
            if n == tries - 1:
                raise
            print(f"{dataset} 第 {n + 1} 次下載失敗（{e}），再試一次")


def field(text, name, pattern=r"-?[0-9][0-9T:+.\-]*"):
    """JSON 或 XML 都能取到 name 的值。"""
    m = re.search(name + r'["\']?\s*[>:]\s*["\']?(' + pattern + ")", text, re.I)
    if not m:
        raise ValueError(f"找不到欄位 {name}")
    return m.group(1)


def parse_grid(text):
    g = {"lon0": float(field(text, "StartPointLongitude")), "lat0": float(field(text, "StartPointLatitude")),
         "res": float(field(text, "GridResolution")), "nx": int(field(text, "GridDimensionX")),
         "ny": int(field(text, "GridDimensionY")), "time": field(text, "DateTime")}
    m = re.search(r'(?:"content"\s*:\s*"|<content>)([^"<]{1000,})', text, re.I)
    if not m:
        raise ValueError("找不到格點內容")
    raw = m.group(1).replace("\\n", ",").replace("\n", ",")
    vals = [float(v) for v in raw.split(",") if v.strip()]
    if len(vals) != g["nx"] * g["ny"]:
        raise ValueError(f"格點數不符 {len(vals)} != {g['nx']}x{g['ny']}")
    g["v"] = vals          # 左下角起，先往東、再往北
    return g


def cells(g, radius_km, home=fetch.HOME, missing=False):
    """半徑內的格點 (lat, lon, 值)；缺值（<= -90）略過，missing=True 則保留。"""
    span_lat = radius_km / 111.0
    span_lon = radius_km / (111.0 * math.cos(math.radians(home[0])))
    lat0, lon0 = g["lat0"] + DLAT, g["lon0"] + DLON
    js = range(max(0, int((home[0] - span_lat - lat0) / g["res"])), min(g["ny"], int((home[0] + span_lat - lat0) / g["res"]) + 2))
    xs = range(max(0, int((home[1] - span_lon - lon0) / g["res"])), min(g["nx"], int((home[1] + span_lon - lon0) / g["res"]) + 2))
    for j in js:
        lat = lat0 + j * g["res"]
        for i in xs:
            lon = lon0 + i * g["res"]
            v = g["v"][j * g["nx"] + i]
            if (missing or v > -90) and fetch.km(home, (lat, lon)) <= radius_km:
                yield lat, lon, v


def grid_max(g, radius_km):
    """半徑內最大值；有效格點不到一半回 None（不能當成沒下雨）。"""
    vals = [v for _, _, v in cells(g, radius_km)]
    expect = math.pi * radius_km ** 2 / (g["res"] * 111) / (g["res"] * 101)
    return max(vals) if len(vals) >= expect / 2 else None


def counts(g, radius_km):
    """診斷用：半徑內各類格點數。-99 與 -999 的實際意義尚待用紀錄確認。"""
    c = {"m999": 0, "m99": 0, "other_neg": 0, "zero": 0, "pos": 0}
    for _, _, v in cells(g, radius_km, missing=True):
        c["m999" if v <= -900 else "m99" if v == -99 else "other_neg" if v < 0 else "zero" if v == 0 else "pos"] += 1
    return c


def diagnose(g, diag, name):
    if diag is not None:
        diag[name] = {"time": g["time"], "town": counts(g, TOWN_KM), "area": counts(g, RADIUS_KM)}


def age_min(iso, now):
    return (now - datetime.fromisoformat(iso)).total_seconds() / 60


def log_times(label, text):
    """診斷用：只印檔頭的時間欄位（公開氣象資訊，不含授權碼）。"""
    found = re.findall(r'["<](\w*(?:Time|Date|sent)\w*)["]?\s*[>:]\s*["]?(\d{4}-\d\d-\d\d[T ][\d:+.\-Z]+)', text, re.I)
    print(label, "時間欄位", found[:12])
    return text


def radar_section(text, now, diag=None):
    g = parse_grid(text)
    diagnose(g, diag, "radar")
    if age_min(g["time"], now) > STALE_MIN:
        raise ValueError(f"回波資料過舊（{g['time']}）")
    # 回波缺值常代表「沒有回波」，因此不套用半數有效的限制
    raw = [v for _, _, v in cells(g, RADIUS_KM, missing=True)]
    # 但整個範圍都是 -999（推定為無觀測）或沒有任何格點時，不能當成沒下雨
    if all(v <= -900 for v in raw):
        raise ValueError("竹東周邊回波無觀測資料")
    vals = [v for v in raw if v > -90]
    wide = [v for _, _, v in cells(g, WIDE_KM, missing=True) if v > -90]
    return {"time": g["time"], "max_dbz": max(vals) if vals else 0.0, "valid": len(vals),
            "wide_dbz": max(wide) if wide else 0.0}


def qpf_section(text, now, diag=None):
    g = parse_grid(text)
    diagnose(g, diag, "qpf")
    if age_min(g["time"], now) > STALE_MIN:
        raise ValueError(f"預報資料過舊（{g['time']}）")
    # -99 視為沒雨（2026-12-09 晴天實測：20 公里內全是 -99、沒有任何 0；推定）。-999 等仍算缺值
    g["v"] = [0.0 if v == -99 else v for v in g["v"]]
    town, area = grid_max(g, TOWN_KM), grid_max(g, RADIUS_KM)
    if town is None or area is None:
        raise ValueError("竹東周邊格點多為缺值")
    return {"time": g["time"], "town_mm": round(town, 2), "max_mm": round(area, 2), "res": g["res"],
            "cells": [[round(a, 4), round(o, 4), round(v, 1)] for a, o, v in cells(g, MAP_KM) if v >= 0.5]}


TW_BOX = (21.5, 26.5, 118.0, 122.5)     # 全台粗格點範圍：南、北、西、東
TW_STRIDE = 4                            # 4x4 格取最大值，約 5 公里一格


def coarse_section(text, now, strict=True):
    """給「換地點」用的全台粗格點（每格取 4x4 的最大值）。缺值 null；-99 視為沒有（與竹東相同的假設）。
    strict=False（雷達）：缺值常代表沒有回波，只在整份都缺值時才算失敗；雨量預報則缺值過半就失敗。"""
    g = parse_grid(text)
    if age_min(g["time"], now) > STALE_MIN:
        raise ValueError(f"資料過舊（{g['time']}）")
    s, n, w, e = TW_BOX
    step = g["res"] * TW_STRIDE
    lat0, lon0 = g["lat0"] + DLAT, g["lon0"] + DLON
    j0, i0 = max(0, math.ceil((s - lat0) / g["res"])), max(0, math.ceil((w - lon0) / g["res"]))
    ny, nx = int((n - s) / step), int((e - w) / step)
    out, seen = [], 0
    for b in range(ny):
        for a in range(nx):
            vals = []
            for dj in range(TW_STRIDE):
                for di in range(TW_STRIDE):
                    j, i = j0 + b * TW_STRIDE + dj, i0 + a * TW_STRIDE + di
                    if j < g["ny"] and i < g["nx"]:
                        v = g["v"][j * g["nx"] + i]
                        if v > -900:
                            vals.append(0.0 if v == -99 else v)
            if vals:
                seen += 1
                out.append(round(max(vals), 1))
            else:
                out.append(None)
    if seen == 0 or (strict and seen < ny * nx / 4):
        raise ValueError("全台格點多為缺值")
    return {"time": g["time"], "res": round(step, 5), "nx": nx, "ny": ny,
            "lat0": round(lat0 + j0 * g["res"] + step / 2 - g["res"] / 2, 4),
            "lon0": round(lon0 + i0 * g["res"] + step / 2 - g["res"] / 2, 4), "v": out}


def frame_section(meta_text, outdir, previous, get=download):
    """previous: 上一版的 frames 清單 [(time, 取得圖檔的函式)]。"""
    url = field(meta_text, "ProductURL", r'https?://[^"<\s]+')
    when = field(meta_text, "DateTime")
    num = r"[0-9.]+\s*[-~]\s*[0-9.]+"
    lon = [float(x) for x in re.findall(r"[0-9.]+", field(meta_text, "LongitudeRange", num))]
    lat = [float(x) for x in re.findall(r"[0-9.]+", field(meta_text, "LatitudeRange", num))]
    os.makedirs(os.path.join(outdir, "frames"), exist_ok=True)
    frames = {t: g for t, g in previous}
    frames[when] = lambda: get(url)
    kept = []
    for t in sorted(frames, reverse=True):
        if age_min(when, datetime.fromisoformat(t)) < -(FRAMES * 10 + 20):
            continue            # 比最新一張舊太多
        name = "frames/" + re.sub(r"[^0-9]", "", t)[:12] + ".png"
        try:
            body = frames[t]()
            if body[:4] != b"\x89PNG":
                raise ValueError("不是 PNG")
        except Exception as e:
            print(f"回放圖略過 {t}: {e}")
            continue
        with open(os.path.join(outdir, name), "wb") as f:
            f.write(body)
        kept.append({"time": t, "file": name})
        if len(kept) == FRAMES:
            break
    if not kept:
        raise ValueError("沒有任何回放圖")
    return {"bounds": [[min(lat), min(lon)], [max(lat), max(lon)]], "frames": kept[::-1]}


def previous_frames(site_url):
    if not site_url:
        return []
    base = site_url.rstrip("/") + "/data/"
    try:
        old = json.loads(download(base + "rain.json", 20))
        return [(f["time"], lambda p=f["file"]: download(base + p, 30)) for f in old["frames"]["data"]["frames"]
                if re.fullmatch(r"frames/\d{12}\.png", f["file"])]
    except Exception as e:
        print(f"沒有上一版回放圖（{e}）")
        return []


def log_summary(log):
    """新舊規則對照（只算帶 rule 欄位的新紀錄）：新規則達標輪數、舊規則達標輪數、只有新規則達標的輪數，
    以及實際推播數。誤報與否要對 accuracy.json 的 alerts（hit／raining／dry）。"""
    new = [e for e in log if e.get("rule")]
    return {"since": new[0]["t"] if new else None, "rounds": len(new),
            "new_wet": sum(1 for e in new if e.get("wet")),
            "old_wet": sum(1 for e in new if e.get("old_wet")),
            "only_new_wet": sum(1 for e in new if e.get("wet") and not e.get("old_wet")),
            "pushed": sum(1 for e in new if e.get("pushed"))}


def run_notify(radar, qpf, state_path, env, now, push=notify.push, log_path=None):
    dbz = radar["data"]["max_dbz"] if radar["ok"] else None
    mm = qpf["data"]["max_mm"] if qpf["ok"] else None
    try:
        with open(state_path, encoding="utf-8") as f:
            state = json.load(f)
    except (OSError, ValueError):
        state = None
    wide = radar["data"].get("wide_dbz") if radar["ok"] else None
    go, state = notify.decide(state, now, dbz, mm, wide)
    print(f"通知判斷 回波={dbz} dBZ 外圍回波={wide} dBZ 預報雨量={mm} mm 符合條件={go}（門檻 {notify.DBZ_MIN} dBZ／{notify.MM_MIN} mm）"
          f" 理由={(state.get('decision') or {}).get('reason')}"
          f" 狀態：已通知這場雨={state.get('handled')} 上次通知回波={state.get('level')} 上次有雨={state.get('last_wet')} 今日已通知={state.get('count')} 則")
    pushed = False
    if go and notify.can_send(env):
        if notify.send(env, notify.message(now, dbz, mm, state.get("escalate", False), wide), state["retry_key"], line=push):
            state = notify.sent(state, now)
            pushed = True
            print("已推播")
    elif go:
        print("符合通知條件，但 ntfy／LINE secrets 都未設定")
    # 決策日誌：每輪一筆（達標與否、理由、狀態），保留最近 288 筆（約 2 天）。
    # 存在通知狀態裡跨輪保留，並發布成 notify-log.json，漏報時不用翻 Actions 日誌猜。
    entry = {**(state.get("decision") or {}), "go": go, "pushed": pushed,
             "handled": state.get("handled"), "level": state.get("level"),
             "last_wet": state.get("last_wet"), "last_notify": state.get("last_notify"),
             "count": state.get("count")}
    state["log"] = (state.get("log") or [])[-287:] + [entry]
    with open(state_path, "w", encoding="utf-8") as f:
        json.dump(state, f)
    if log_path:
        try:
            os.makedirs(os.path.dirname(log_path) or ".", exist_ok=True)
            with open(log_path, "w", encoding="utf-8") as f:
                json.dump({"updated": now.isoformat(timespec="seconds"), "rule": notify.RULE,
                           "rules": {"new": {"dbz": notify.DBZ_MIN, "wide_dbz": notify.DBZ_WIDE_MIN, "mm": notify.MM_MIN,
                                             "confirm": notify.DBZ_CONFIRM, "strong_mm": notify.MM_STRONG},
                                     "old": notify.OLD_RULE},
                           "summary": log_summary(state["log"]), "log": state["log"]},
                          f, ensure_ascii=False, separators=(",", ":"))
        except OSError as e:
            print("通知決策日誌寫檔失敗", type(e).__name__)
    return {"key": accuracy.key_of(state["retry_key"]), "dbz": dbz, "mm": mm, "pushed": pushed} if go else None


def main(outdir="site/data", state_path="notify-state.json", phase="all"):
    """phase: all＝全做；notify＝只做判斷與通知（要最快送出）；rest＝其餘（通知結果取自 notify 階段）。"""
    key = os.environ.get("CWA_API_KEY", "").strip()
    if not key:
        sys.exit("缺少環境變數 CWA_API_KEY")
    now = datetime.now(fetch.TPE)
    diag = {}
    texts = {}

    raw_dir = os.path.dirname(state_path) or "."

    def get(name, dataset):
        raw = os.path.join(raw_dir, f"raw-{dataset}.txt")
        if phase == "rest" and os.path.exists(raw):          # 通知階段剛抓過，直接用，不再打一次 API
            with open(raw, encoding="utf-8") as f:
                texts[name] = f.read()
        else:                                                # 通知階段要快：單檔 30 秒上限、失敗再試一次
            texts[name] = file_text(dataset, key, *((NOTIFY_TIMEOUT, 2) if phase == "notify" else ()))
            if phase == "notify":
                with open(raw, "w", encoding="utf-8") as f:
                    f.write(texts[name])
        return log_times(name, texts[name])
    radar = fetch.section(lambda: radar_section(get("回波格點", "O-A0059-001"), now, diag))
    qpf = fetch.section(lambda: qpf_section(get("1小時預報", "F-B0046-001"), now, diag))
    alert_path = os.path.join(os.path.dirname(state_path) or ".", "notify-alert.json")
    if phase == "rest":                  # 通知已在 notify 階段送出，這裡只讀結果給準確度紀錄用
        try:
            with open(alert_path, encoding="utf-8") as f:
                alert = json.load(f)
        except (OSError, ValueError):
            alert = None
    else:
        alert = run_notify(radar, qpf, state_path, os.environ, now,
                           log_path=os.path.join(outdir, "notify-log.json"))  # 先通知，圖檔慢慢抓
        with open(alert_path, "w", encoding="utf-8") as f:
            json.dump(alert, f)
        try:             # 大雨雨帶提醒（北到中）：失敗不能擋住其他通知與部署
            heavyrain.run(coarse_section(texts["回波格點"], now, False),
                          os.path.join(os.path.dirname(state_path) or ".", "heavy-state.json"),
                          os.environ, now, notify.push)
        except Exception as e:
            print("大雨雨帶判斷失敗", type(e).__name__)
        if phase == "notify":
            return
    try:
        accuracy.run(outdir, os.path.join(os.path.dirname(state_path), "accuracy.json"),
                     os.environ.get("SITE_URL"), now, alert)
    except Exception as e:               # 紀錄失敗不能擋住通知與部署
        print("準確度紀錄失敗", type(e).__name__)
    frames = fetch.section(lambda: frame_section(log_times("回放圖", file_text("O-A0058-006", key)), outdir,
                                                 previous_frames(os.environ.get("SITE_URL"))))
    for n, s in (("回波格點", radar), ("1小時預報", qpf), ("回放圖", frames)):
        print(n, "OK" if s["ok"] else "失敗 " + s["error"])
    print("格點統計", diag)
    os.makedirs(outdir, exist_ok=True)
    try:                 # 0～3 小時雷達外推（原型）：失敗不能影響其他資料
        nowcast.run(parse_grid(texts["回波格點"]), DLAT, DLON,
                    os.path.join(os.path.dirname(state_path) or ".", "nowcast-state.json"),
                    os.path.join(outdir, "nowcast.json"), fetch.HOME, now,
                    score_path=os.path.join(os.path.dirname(state_path) or ".", "nowcast-score.json"),
                    site_url=os.environ.get("SITE_URL"))
    except Exception as e:
        print("極短時外推失敗", type(e).__name__)
    def coarse(k, strict):
        if k not in texts:
            raise ValueError("原始資料未取得")
        return coarse_section(texts[k], now, strict)
    tw = {"回波格點": fetch.section(lambda: coarse("回波格點", False)), "1小時預報": fetch.section(lambda: coarse("1小時預報", True))}
    for n, sec in tw.items():
        print("全台粗格點", n, "OK" if sec["ok"] else "失敗 " + sec["error"])
    with open(os.path.join(outdir, "rain.json"), "w", encoding="utf-8") as f:
        json.dump({"radar": radar, "qpf": qpf, "frames": frames, "diag": diag, "built": fetch.now()}, f,
                  ensure_ascii=False, separators=(",", ":"))
    try:                 # 換地點用的粗格點寫不出來，不能影響主要資料
        with open(os.path.join(outdir, "rain_tw.json"), "w", encoding="utf-8") as f:
            json.dump({"radar": tw["回波格點"], "qpf": tw["1小時預報"], "built": fetch.now()}, f,
                      ensure_ascii=False, separators=(",", ":"))
    except Exception as e:
        print("全台粗格點寫檔失敗", type(e).__name__)


if __name__ == "__main__":
    main(*sys.argv[1:])
