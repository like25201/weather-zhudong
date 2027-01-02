#!/usr/bin/env python3
"""竹東體感溫度（任務 20261226-01）：Open-Meteo DWD ICON 模式的逐時 apparent_temperature。
只給早報與晚報的竹東那一行；是模式估算，不是氣象署觀測或預報，不和氣象署氣溫混算。
用法: feel.py <site/data>　寫出 feel.json；抓不到就刪掉舊檔並正常結束（不擋部署）。"""
import json, math, os, sys, urllib.request
from datetime import datetime, timedelta

import fetch
import insights

API = "https://api.open-meteo.com/v1/dwd-icon"     # 和首頁雨區圖同一個模式
URL = (f"{API}?latitude={fetch.HOME[0]}&longitude={fetch.HOME[1]}"
       "&hourly=apparent_temperature&timezone=Asia%2FTaipei&forecast_days=3")
FILE = "feel.json"
MAX_AGE = timedelta(hours=12)
HEAVY = ("寒流", "強烈大陸冷氣團")                  # 只有這兩級才加重體感詞
WORDS = ((6, "嚴寒"), (10, "偏寒"))                 # 體感（四捨五入後）≤6 嚴寒、≤10 偏寒（不和三級詞「寒冷」混用）
# 最低體感出現時段（Liu 2026-12-26）：(該時段最後一個整點, 名稱)
PERIODS = ((4, "凌晨"), (8, "清晨"), (10, "上午"), (13, "中午"), (15, "下午"), (18, "傍晚"), (23, "晚上"))


def download(outdir, now, opener=urllib.request.urlopen):
    """回傳是否寫出 feel.json。"""
    path = os.path.join(outdir, FILE)
    try:
        with opener(URL, timeout=20) as r:
            hourly = json.load(r)["hourly"]
        rows = [{"t": t, "at": v} for t, v in zip(hourly["time"], hourly["apparent_temperature"])]
        if not any(r["at"] is not None for r in rows):
            raise ValueError("沒有任何體感值")
        os.makedirs(outdir, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"fetched": now.isoformat(timespec="seconds"),
                       "source": "Open-Meteo DWD ICON apparent_temperature（模式估算，CC BY 4.0）",
                       "lat": fetch.HOME[0], "lon": fetch.HOME[1], "data": rows}, f, ensure_ascii=False)
    except Exception as e:
        print("體感：抓不到", type(e).__name__)
        if os.path.exists(path):          # 不留舊檔讓後面誤用
            os.remove(path)
        return False
    print(f"體感：取得 {len(rows)} 個逐時值")
    return True


def load(datadir):
    try:
        with open(os.path.join(datadir, FILE), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def lowest(doc, day, start_hour, now):
    """day（YYYY-MM-DD）start_hour 時到 23 時的最低體感，回 (四捨五入值, 時段名)；同值取最早那一小時。
    檔案超過 12 小時，或這段有任一小時缺值，回 None。"""
    try:
        if now - datetime.fromisoformat(doc["fetched"]) > MAX_AGE:
            return None
        got = {int(r["t"][11:13]): float(r["at"]) for r in doc["data"]
               if r["t"].startswith(day) and r["at"] is not None}
    except (KeyError, TypeError, ValueError):
        return None
    hours = range(start_hour, 24)
    if any(h not in got for h in hours):
        return None
    hour = min(hours, key=got.get)          # 同值時 min 回最早的
    period = next(name for last, name in PERIODS if hour <= last)
    return math.floor(got[hour] + 0.5), period


def highest(doc, day, now, hours=range(12, 18)):
    """day 下午（12–17 時）最高體感（四捨五入）；缺任一小時或資料過舊回 None。"""
    try:
        if now - datetime.fromisoformat(doc["fetched"]) > MAX_AGE:
            return None
        got = {int(r["t"][11:13]): float(r["at"]) for r in doc["data"]
               if r["t"].startswith(day) and r["at"] is not None}
    except (KeyError, TypeError, ValueError):
        return None
    if any(h not in got for h in hours):
        return None
    return math.floor(max(got[h] for h in hours) + 0.5)


def phrase(low, taipei_low):
    """low 是 lowest() 的結果。「清晨體感約 3° 嚴寒（模式估算）」。加重詞要同時有冷空氣等級與夠低的體感值。"""
    value, period = low
    word = ""
    if insights.cold_level(taipei_low) in HEAVY:
        word = next((" " + w for limit, w in WORDS if value <= limit), "")
    return f"{period}體感約 {value}°{word}（模式估算）"


def redundant(doc, day, start_hour, value, temps):
    """體感沒有多給資訊就省略（任務 20261229-01，早晚報同一條）：不低於當日低溫，或和同時段氣溫
    差不到 2° 又沒到偏寒（≤10°）／悶熱（≥30°）。value＝lowest() 的體感值；temps＝{時: 氣溫}。"""
    if value is None or not temps:
        return False
    at = {int(r["t"][11:13]): float(r["at"]) for r in doc["data"]
          if r["t"].startswith(day) and r["at"] is not None}
    air = temps.get(min(range(start_hour, 24), key=at.get))      # lowest() 已確認這段齊全
    plain = air is not None and abs(value - air) < 2 and 10 < value < 30
    return value >= min(temps.values()) or plain


def today_line(fc, doc, now, taipei_low):
    """早報用：「竹東今天 8–11°，清晨體感約 3°（模式估算）」。氣溫（氣象署逐時預報）與體感
    都取今天 6 時以後；任一邊缺就整句不寫（回 None）。
    體感沒有多給資訊時只留氣溫（任務 20261229-01）：體感不低於當日低溫，或和同時段氣溫
    差不到 2° 又沒到偏寒（≤10°）／悶熱（≥30°）。"""
    day = now.date().isoformat()
    low = lowest(doc, day, 6, now)
    sec = (fc or {}).get("hourly") or {}
    if low is None or not sec.get("ok") or sec.get("stale"):
        return None
    temps = {}
    for r in (sec.get("data") or {}).get("溫度", []):
        t, v = r.get("t") or "", insights._num(r.get("Temperature"))
        if t.startswith(day) and v is not None and int(t[11:13]) >= 6:
            temps[int(t[11:13])] = v
    # 早上和午後都要有值，才能說是今天的高低溫
    if not temps or min(temps) > 9 or max(temps) < 15:
        return None
    base = f"竹東今天 {min(temps.values()):g}–{max(temps.values()):g}°"
    if redundant(doc, day, 6, low[0], temps):
        return base
    return f"{base}，{phrase(low, taipei_low)}"


if __name__ == "__main__":
    download(sys.argv[1], datetime.now(fetch.TPE))
