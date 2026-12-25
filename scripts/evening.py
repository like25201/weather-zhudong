#!/usr/bin/env python3
"""天氣晚報：約 19:00 推一則 LINE 文字（明天竹東重點、冷空氣分級、趨勢、低溫特報、五區）。
用法: evening.py <資料目錄> <狀態檔>
環境變數 EVENING_MODE: auto（排程，19:00–21:00）/ preview（只印不傳）/ send（立刻傳）"""
import os, sys, uuid
from datetime import datetime, time as clock, timedelta

import coldalert
import feel
import fetch
import insights
import morning
import notify

START, END = clock(19, 0), clock(21, 0)
WAIT_UNTIL = clock(20, 0)     # 竹東預報整份缺的時候，這之前先不發、等下一輪
MAX_TRIES = 6                 # 同一晚 LINE 傳送最多試幾次（每 10 分鐘一輪）
STALE_LIMIT = timedelta(hours=12)
SLOTS = (("清晨", 0, 6), ("上午", 6, 12), ("下午", 12, 18), ("晚上", 18, 24))
TREND_STEP = 3                # 高溫差達這個值（°C）才寫回升／下降


def md(iso):
    return f"{int(iso[5:7])}/{int(iso[8:10])}"


def usable(sec, now):
    """(資料, 註記)。超過 12 小時或時間不明的沿用舊資料不用。"""
    if not isinstance(sec, dict) or not sec.get("data"):
        return None, ""
    if not sec.get("stale"):
        return (sec["data"], "") if sec.get("ok") else (None, "")
    try:
        fetched = datetime.fromisoformat(sec["fetched"])
        if now - fetched > STALE_LIMIT:
            return None, ""
    except (KeyError, TypeError, ValueError):
        return None, ""
    return sec["data"], f"（沿用 {fetched:%m/%d %H:%M} 抓的舊資料）"


def _rows(hourly, element, key, day):
    for r in (hourly or {}).get(element, []):
        t, v = r.get("t") or "", insights._num(r.get(key))
        if t.startswith(day) and v is not None:
            yield int(t[11:13]), v


def home_lines(hourly, day, felt=None):
    """明天竹東：高低溫、溫差、各時段降雨機率（取自逐時預報，和網站逐時表同一份）。"""
    temps = list(_rows(hourly, "溫度", "Temperature", day))
    hours = [h for h, _ in temps]
    # 清晨和午後都要有值，才能說是整天的高低溫
    if hours and min(hours) <= 6 and max(hours) >= 15:
        lo, hi = min(v for _, v in temps), max(v for _, v in temps)
        out = [f"氣溫 {lo:g}–{hi:g}°，溫差 {hi - lo:g}°" + (f"，{felt}" if felt else "")]
    else:
        out = ["氣溫：明天整天的逐時資料不齊，不寫高低溫"]
    pops = list(_rows(hourly, "3小時降雨機率", "ProbabilityOfPrecipitation", day))
    if not pops:
        return out + ["降雨機率：無資料"]
    parts = []
    for name, a, b in SLOTS:
        got = [v for h, v in pops if a <= h < b]
        parts.append(f"{name} {max(got):g}%" if got else f"{name} 無資料")
    return out + ["降雨機率：" + "、".join(parts)]


def cold_line(taipei, day):
    lo = (taipei or {}).get(day)
    if lo is None:
        return "冷空氣：沒有台北預報資料，不定級"
    word = insights.cold_wording(lo)
    return f"冷空氣：台北低溫 {lo:g}°，{word}" if word else f"冷空氣：台北低溫 {lo:g}°，未達分級"


def trend_line(days, tomorrow):
    """明天之後兩天（和網站一週預報同一份日資料）。"""
    base = datetime.fromisoformat(tomorrow).date()
    by = {d.get("date"): d for d in days or []}
    parts, last_hi = [], None
    for n in (1, 2):
        iso = (base + timedelta(days=n)).isoformat()
        d = by.get(iso) or {}
        if d.get("lo") is None or d.get("hi") is None:
            parts.append(f"{md(iso)} 無資料")
            continue
        pop = "" if d.get("pop") is None else f" 雨{d['pop']:g}%"
        parts.append(f"{md(iso)} {d['lo']:g}–{d['hi']:g}°{pop}")
        if n == 2:
            last_hi = d["hi"]
    text = "之後兩天：" + "、".join(parts)
    first_hi = (by.get(tomorrow) or {}).get("hi")
    if first_hi is not None and last_hi is not None:
        diff = last_hi - first_hi
        word = "回升" if diff >= TREND_STEP else "下降" if diff <= -TREND_STEP else "變化不大"
        text += f"；高溫{word}"
    return text


def alert_line(key, now, get):
    """和低溫特報推播共用資料集與解析。只涵蓋低溫特報。"""
    try:
        if not key:
            raise ValueError("缺授權碼")
        act = coldalert.parse(get(coldalert.DATASET, key), now)
    except Exception as e:
        print("晚報：低溫特報讀不到", type(e).__name__)
        return "低溫特報：抓不到，未確認"
    if act is None:
        return "低溫特報：查無生效中"
    color = lambda r: coldalert.NAME[r] + "燈號" if r else "燈號未標示"
    if not act["areas"]:
        home = "竹東是否在內未標示"
    else:
        home = f"竹東在名單內（{color(act['zhudong'])}）" if act["zhudong"] else "竹東不在名單內"
    until = act["expires"].astimezone(fetch.TPE)
    return f"低溫特報：最高{color(act['rank'])}，{home}，到 {until:%m/%d %H:%M}"


def region_lines(key, day, get):
    """五區明天：縣市預報平均（和早報同一算法）。缺的區照寫無資料。"""
    try:
        data = morning.counties(get("F-D0047-089", key))
        regs = morning.regions({c: morning.county_summary(data[c], day)
                                for _, cs in morning.REGIONS for c in cs if c in data})
    except Exception as e:
        print("晚報：五區預報讀不到", type(e).__name__)
        return ["五區：縣市預報抓不到"]
    out = ["五區（明天 6 時後，縣市平均）"]
    for r in regs:
        if r["name"] == "中～屏":                 # 只記在 log，供核對體感詞依據
            wet, total = morning.rain_slots(r)
            rh = "無資料" if r["rh"] is None else f"{r['rh']:.0f}%"
            print(f"晚報：中～屏判定依據 有雨時段 {wet}/{total}、濕度 {rh}")
        if r["lo"] is None or r["hi"] is None:
            out.append(f"{r['name']}：無資料")
            continue
        pops = [p for p in r["pops"] if p is not None]
        rain = f"雨最高 {max(pops)}%" if pops else "降雨機率無資料"
        short = f"（{r['count']}/{r['total']} 縣市）" if r["count"] < r["total"] else ""
        out.append(f"{r['name']}：{r['lo']}–{r['hi']}°，{rain}，{morning.phrase(r)}{short}")
    return out


def compose(fc, now, key, get, felt_doc=None):
    """回傳 (訊息, 竹東預報是否至少有一份)。"""
    fc = fc or {}
    day = (now + timedelta(days=1)).date().isoformat()
    hourly, hnote = usable(fc.get("hourly"), now)
    weekly, wnote = usable(fc.get("weekly"), now)
    try:
        days = insights.daily_series(weekly) if weekly else []
    except Exception:
        days = []
    lines = [f"天氣晚報｜明天 {md(day)} 竹東{hnote}"]
    value = feel.lowest(felt_doc, day, 0, now)          # 和氣溫同一段：明天 0–23 時
    felt = None if value is None else feel.phrase(value, morning.taipei_lows_from(fc).get(day))
    lines += home_lines(hourly, day, felt)
    lines.append(cold_line(morning.taipei_lows_from(fc), day))
    lasting = insights.cold_duration(fc.get("hourly"), now)
    if lasting:
        lines.append(f"低溫持續：{lasting}")
    lines.append(trend_line(days, day) + wnote)
    lines.append(alert_line(key, now, get))
    lines.append("")
    lines += region_lines(key, day, get)
    used = felt and any(felt in ln for ln in lines)
    lines.append("資料：中央氣象署" + ("；體感：Open-Meteo 模式（CC BY 4.0）" if used else ""))
    return "\n".join(lines), bool(hourly or weekly)


def run(datadir, state_path, env, now, get=fetch.get, send=notify.push):
    """回傳是否有推播。"""
    mode = env.get("EVENING_MODE") or "auto"
    today = now.date().isoformat()
    state = morning.load(state_path) or {}
    if state.get("date") != today:
        state = {"date": today, "sent": False, "tries": 0}
    if mode == "auto":
        if not START <= now.time() < END:
            return False
        if state.get("sent"):
            print("晚報：今晚已推播")
            return False
        if state.get("tries", 0) >= MAX_TRIES:
            print(f"晚報：今晚已失敗 {MAX_TRIES} 次，不再重試")
            return False
    text, has_home = compose(morning.load(os.path.join(datadir, "forecast.json")), now,
                             env.get("CWA_API_KEY", "").strip(), get,
                             feel.load(datadir))
    if mode == "preview":
        print(text)
        return False
    if mode == "auto" and not has_home and now.time() < WAIT_UNTIL:
        print("晚報：竹東預報缺，下一輪再試")
        return False
    token, user = env.get("LINE_TOKEN", "").strip(), env.get("LINE_USER_ID", "").strip()
    if not (token and user):
        print("晚報：缺少 LINE 設定，未傳送")
        return False
    # 排程：同一晚固定 retry key，狀態快取遺失或回應逾時也不會重複送達
    retry = str(uuid.uuid5(uuid.NAMESPACE_URL, "evening/" + today)) if mode == "auto" else str(uuid.uuid4())
    ok = send(token, user, text, retry)
    state = {**state, "sent": bool(ok) or state.get("sent", False), "tries": state.get("tries", 0) + (0 if ok else 1)}
    if mode == "auto":                       # 手動試傳不佔當晚的排程那一次
        morning.dump(state_path, state)
    print("晚報已推播" if ok else f"晚報傳送失敗（第 {state['tries']} 次）")
    return bool(ok)


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2], os.environ, datetime.now(fetch.TPE))
