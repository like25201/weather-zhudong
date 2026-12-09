#!/usr/bin/env python3
"""觀測快照：每小時留一份，保留 24 小時，供觀測頁回看。
用法：history.py <site/data> <histdir>；有新快照時印出 saved=true。"""
import json
import os
import shutil
import sys
from datetime import datetime, timedelta, timezone

TW = timezone(timedelta(hours=8))
KEEP_HOURS = 24
WEATHER = ["time", "wx", "temp", "rh", "pres", "wind", "gust"]
RAIN = ["time", "today", "m10", "h1", "h3", "h6", "h12", "h24"]


def when(iso):
    t = datetime.fromisoformat(iso)
    return t if t.tzinfo else t.replace(tzinfo=TW)


def pick(section, keys, now):
    """只收 3 小時內的觀測；前一天的觀測不帶「今日雨量」。"""
    out = {}
    for s in (section or {}).get("data") or []:
        try:
            t = when(s["time"])
            if now - t <= timedelta(hours=3):
                same_day = t.astimezone(TW).date() == now.astimezone(TW).date()
                out[s["id"]] = [None if k == "today" and not same_day else s.get(k) for k in keys]
        except (KeyError, TypeError, ValueError):
            continue
    return out


def update(outdir, histdir, now):
    os.makedirs(histdir, exist_ok=True)
    local = now.astimezone(TW)
    name = local.strftime("%Y%m%d%H") + ".json"
    saved = False
    path = os.path.join(histdir, name)
    if not os.path.exists(path):
        with open(os.path.join(outdir, "obs.json"), encoding="utf-8") as f:
            obs = json.load(f)
        snap = {"t": local.isoformat(timespec="minutes"),
                "weatherKeys": WEATHER, "weather": pick(obs.get("weather"), WEATHER, now),
                "rainKeys": RAIN, "rain": pick(obs.get("rain"), RAIN, now)}
        if snap["weather"] and snap["rain"]:      # 有一類抓失敗就等下一次
            with open(path, "w", encoding="utf-8") as f:
                json.dump(snap, f, ensure_ascii=False, separators=(",", ":"))
            saved = True
    oldest = (local - timedelta(hours=KEEP_HOURS)).strftime("%Y%m%d%H") + ".json"
    files = []
    for n in sorted(os.listdir(histdir)):
        if len(n) == 15 and n[:10].isdigit() and n.endswith(".json"):
            if n < oldest:
                os.remove(os.path.join(histdir, n))
            else:
                files.append(n)
    dest = os.path.join(outdir, "hist")
    os.makedirs(dest, exist_ok=True)
    index = []
    for n in files:
        try:
            with open(os.path.join(histdir, n), encoding="utf-8") as f:
                index.append({"file": n, "t": json.load(f)["t"]})
        except (ValueError, KeyError):
            continue
        shutil.copy(os.path.join(histdir, n), os.path.join(dest, n))
    with open(os.path.join(dest, "index.json"), "w", encoding="utf-8") as f:
        json.dump(index, f, separators=(",", ":"))
    return saved


if __name__ == "__main__":
    print(f"saved={'true' if update(sys.argv[1], sys.argv[2], datetime.now(timezone.utc)) else 'false'}")
