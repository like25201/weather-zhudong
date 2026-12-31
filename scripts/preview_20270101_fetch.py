#!/usr/bin/env python3
"""任務 20270101-01 預覽取資料（臨時，取完即刪）：今早正式早報用的網站資料＋早報狀態＋氣象署縣市預報。
用法: preview_20270101_fetch.py <已解開的網站目錄> <早報快取目錄> <輸出目錄>"""
import glob, json, os, shutil, sys
from datetime import datetime

import fetch
import morning

site, cache, out = sys.argv[1], sys.argv[2], sys.argv[3]
data = os.path.join(site, "data")
os.makedirs(out, exist_ok=True)


def save(name, obj):
    with open(os.path.join(out, name), "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))


for name in ("forecast.json", "feel.json", "morning.json", "typhoon.json"):
    if os.path.exists(os.path.join(data, name)):
        shutil.copyfile(os.path.join(data, name), os.path.join(out, name))
obs = morning.load(os.path.join(data, "obs.json"), {}) or {}
near = lambda s: s.get("lat") and fetch.km(fetch.HOME, (s["lat"], s["lon"])) <= 12
save("obs.json", obs)
hist = {}
for path in sorted(glob.glob(os.path.join(data, "hist", "2*.json"))):
    snap = morning.load(path, {}) or {}
    ids = {s["id"] for s in ((obs.get("rain") or {}).get("data") or []) if near(s)}
    hist[os.path.basename(path)[:10]] = {"t": snap.get("t"), "rainKeys": snap.get("rainKeys"),
                                        "rain": {k: v for k, v in (snap.get("rain") or {}).items() if k in ids}}
save("rain_hist.json", hist)

meta = morning.load(os.path.join(data, "morning.json"), {}) or {}
for key, dst in (("file", "card-sent.jpg"), ("warn-cold", "warn-cold-sent.jpg")):
    if meta.get(key) and os.path.exists(os.path.join(data, meta[key])):
        shutil.copyfile(os.path.join(data, meta[key]), os.path.join(out, dst))
maps = ((morning.load(os.path.join(data, "typhoon.json"), {}) or {}).get("maps") or {}).get("data") or []
m = next((x for x in maps if x.get("label") in ("0–12 小時", "0-12 小時")), None)
if m and os.path.exists(os.path.join(data, m["file"])):
    shutil.copyfile(os.path.join(data, m["file"]), os.path.join(out, "qpf12" + os.path.splitext(m["file"])[1]))
state = morning.load(os.path.join(cache, "state.json"), {})
save("state.json", state)

key = os.environ["CWA_API_KEY"].strip()
save("counties.json", {"fetched": datetime.now(fetch.TPE).isoformat(timespec="seconds"),
                       "d089": morning.counties(fetch.get("F-D0047-089", key)),
                       "d091": morning.counties(fetch.get("F-D0047-091", key))})
