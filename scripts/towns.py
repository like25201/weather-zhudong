#!/usr/bin/env python3
"""各鄉鎮預報（換地點用）。每 3 小時更新一次，某縣失敗就沿用舊檔。
用法：towns.py fetch|publish <site/data> <towndir>；fetch 有更新時印出 saved=true（其他訊息走 stderr）。"""
import json
import os
import shutil
import sys
import time

import fetch

# 鄉鎮預報資料集：每縣市一組，3 天 = F-D0047-001＋4k，一週 = 再加 2
PAIRS = [(f"F-D0047-{1 + 4 * k:03d}", f"F-D0047-{3 + 4 * k:03d}") for k in range(22)]
HOURLY = ["溫度", "體感溫度", "3小時降雨機率", "相對濕度", "風向", "風速", "天氣現象"]
WEEKLY = ["天氣現象", "最高溫度", "最低溫度", "12小時降雨機率"]
MAX_AGE = 3 * 3600
BUDGET = 100


def log(msg):
    print(msg, file=sys.stderr)


def parse(records, keep):
    """回傳 (縣市名, {鄉鎮: {lat, lon, data}})。"""
    county, towns = None, {}
    for group in records.get("Locations", []):
        county = group.get("LocationsName") or county
        for loc in group.get("Location", []):
            name = loc.get("LocationName")
            data = {k: v for k, v in fetch.elements(loc).items() if k in keep}
            if name and data:
                towns[name] = {"lat": fetch.num(loc.get("Latitude")), "lon": fetch.num(loc.get("Longitude")), "data": data}
    if not county or not towns:
        raise ValueError("鄉鎮預報結構不認得")
    return county, towns


def county_file(get, hourly_id, weekly_id):
    county, hourly = parse(get(hourly_id), HOURLY)
    county2, weekly = parse(get(weekly_id), WEEKLY)
    if county != county2:
        raise ValueError(f"兩份資料縣市不同：{county}／{county2}")
    towns = {n: {"lat": h["lat"], "lon": h["lon"], "hourly": h["data"], "weekly": weekly[n]["data"]}
             for n, h in hourly.items() if n in weekly}
    if not towns:
        raise ValueError("沒有同時有兩種預報的鄉鎮")
    return {"county": county, "fetched": fetch.now(), "ids": [hourly_id, weekly_id], "towns": towns}


def read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def write(path, data):
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(path + ".tmp", path)


def refresh(towndir, get, clock=time.time):
    """抓過期的縣市；每抓完一個就落地，被中斷也不白做。最久沒嘗試的先抓。"""
    os.makedirs(towndir, exist_ok=True)
    start, saved = clock(), False
    state_path = os.path.join(towndir, "state.json")
    state = read(state_path) or {}
    ok, tried = state.get("ok", {}), state.get("tried", {})
    names = [f"c{i:02d}.json" for i in range(len(PAIRS))]
    due = sorted((n for n in names if start - ok.get(n, 0) >= MAX_AGE), key=lambda n: tried.get(n, 0))
    for name in due:
        if clock() - start > BUDGET:
            log("超過時間上限，其餘下次再抓")
            break
        hid, wid = PAIRS[names.index(name)]
        tried[name] = start
        try:
            write(os.path.join(towndir, name), county_file(get, hid, wid))
            ok[name], saved = start, True
        except Exception as e:
            log(f"{hid}/{wid} 失敗：{e if isinstance(e, (RuntimeError, ValueError)) else type(e).__name__}")
        write(state_path, {"ok": ok, "tried": tried})
    return saved


def publish(outdir, towndir):
    """把快取裡的檔案放進網站（不連網）。"""
    dest = os.path.join(outdir, "towns")
    os.makedirs(dest, exist_ok=True)
    index = []
    for i in range(len(PAIRS)):
        name = f"c{i:02d}.json"
        c = read(os.path.join(towndir, name))
        if not c:
            continue
        shutil.copy(os.path.join(towndir, name), os.path.join(dest, name))
        index.append({"county": c["county"], "file": name,
                      "towns": [[n, t["lat"], t["lon"]] for n, t in c["towns"].items()]})
    write(os.path.join(dest, "index.json"), index)
    all_towns = [t for c in index for t in c["towns"]]
    log(f"鄉鎮預報：{len(index)} 縣市、{len(all_towns)} 鄉鎮，其中 {sum(1 for t in all_towns if t[1] and t[2])} 有座標")


def main(cmd, outdir, towndir):
    if cmd == "publish":
        publish(outdir, towndir)
        return
    key = os.environ.get("CWA_API_KEY", "").strip()
    if not key:
        sys.exit("缺少 CWA_API_KEY")
    ok = refresh(towndir, lambda ds: fetch.get(ds, key, timeout=20, tries=1))
    print(f"saved={'true' if ok else 'false'}")


if __name__ == "__main__":
    main(*sys.argv[1:])
