#!/usr/bin/env python3
"""雷達回波格點、1 小時降雨預報、回放圖；並呼叫快下雨通知。
用法: python scripts/radar.py <輸出目錄> <通知狀態檔>"""
import json, math, os, re, sys, urllib.parse, urllib.request
from datetime import datetime

import accuracy
import fetch
import notify

FILEAPI = "https://opendata.cwa.gov.tw/fileapi/v1/opendataapi/"
RADIUS_KM = 20          # 通知範圍
TOWN_KM = 3             # 首頁「竹東會不會下雨」取樣範圍
MAP_KM = 80             # 網頁地圖顯示預報雨區的範圍
STALE_MIN = 40          # 超過就視為沒資料
FRAMES = 12             # 回放張數（10 分鐘一張）
# 格點是 TWD67，轉 WGS84 的平均偏移
DLON, DLAT = 0.0081, -0.0018


def download(url, timeout=90):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.read()
    except Exception as e:               # 不可印出 url（可能含授權碼）
        raise RuntimeError(f"下載失敗 {getattr(e, 'code', type(e).__name__)}")


def file_text(dataset, key):
    q = urllib.parse.urlencode({"Authorization": key, "downloadType": "WEB", "format": "JSON"})
    return download(FILEAPI + dataset + "?" + q).decode("utf-8-sig", "replace")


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
    return {"time": g["time"], "max_dbz": max(vals) if vals else 0.0, "valid": len(vals)}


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


def run_notify(radar, qpf, state_path, env, now, push=notify.push):
    dbz = radar["data"]["max_dbz"] if radar["ok"] else None
    mm = qpf["data"]["max_mm"] if qpf["ok"] else None
    try:
        with open(state_path, encoding="utf-8") as f:
            state = json.load(f)
    except (OSError, ValueError):
        state = None
    go, state = notify.decide(state, now, dbz, mm)
    token, user = env.get("LINE_TOKEN", "").strip(), env.get("LINE_USER_ID", "").strip()
    pushed = False
    if go and token and user:
        if push(token, user, notify.message(now, dbz, mm), state["retry_key"]):
            state = notify.sent(state)
            pushed = True
            print("已推播")
    elif go:
        print("符合通知條件，但 LINE secrets 未設定")
    with open(state_path, "w", encoding="utf-8") as f:
        json.dump(state, f)
    return {"key": accuracy.key_of(state["retry_key"]), "dbz": dbz, "mm": mm, "pushed": pushed} if go else None


def main(outdir="site/data", state_path="notify-state.json"):
    key = os.environ.get("CWA_API_KEY", "").strip()
    if not key:
        sys.exit("缺少環境變數 CWA_API_KEY")
    now = datetime.now(fetch.TPE)
    diag = {}
    radar = fetch.section(lambda: radar_section(log_times("回波格點", file_text("O-A0059-001", key)), now, diag))
    qpf = fetch.section(lambda: qpf_section(log_times("1小時預報", file_text("F-B0046-001", key)), now, diag))
    alert = run_notify(radar, qpf, state_path, os.environ, now)       # 先通知，圖檔慢慢抓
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
    with open(os.path.join(outdir, "rain.json"), "w", encoding="utf-8") as f:
        json.dump({"radar": radar, "qpf": qpf, "frames": frames, "diag": diag, "built": fetch.now()}, f,
                  ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__":
    main(*sys.argv[1:])
