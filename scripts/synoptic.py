"""地面圖「規則判讀」：只用測站實測（氣壓、風）與竹東逐時預報（風向、氣溫、降雨機率）依固定規則組句。
不是人工判讀。沒有資料支持的句子就不講；冷高壓「位置」只能由風向粗估方位（不是中心座標）。
介面：judge(stations, hourly, overview, now) → 句子清單（可能為空）。"""
import math
import re
from datetime import datetime, timedelta

import insights

# 氣壓門檻（hPa）：低地測站氣壓前 20 名的中位數，粗略當海平面氣壓用
HP_STRONG, HP_MID = 1024.0, 1020.0
GUST_STRONG = 17.2          # m/s，約 8 級
NE_SHARE = 0.5              # 北部＋東半部測站吹偏北到東北風的比例達此才說東北季風明顯
NE_MIN_STATIONS = 20
STALE = timedelta(hours=2)

COMPASS = {"北風": 0, "東北風": 45, "東風": 90, "東南風": 135, "南風": 180, "西南風": 225, "西風": 270, "西北風": 315}
NAMES8 = ["北", "東北", "東", "東南", "南", "西南", "西", "西北"]


def wind_deg(text):
    return COMPASS.get((text or "").replace("偏", "").replace("風向", "").strip())


def bearing_name(deg):
    return NAMES8[round((deg % 360) / 45) % 8]


def northerly(deg):
    """偏北到東北（0–90°），含些許偏差。"""
    return deg is not None and (deg >= 337.5 or deg <= 100)


def hour_word(t):
    h = t.hour
    return ("凌晨" if h < 6 else "上午" if h < 11 else "中午" if h < 13 else "下午" if h < 17 else "傍晚" if h < 19 else "晚間") + f" {h} 時"


def high_pressure(stations):
    ps = sorted((s["pres"] for s in stations if s.get("pres") is not None), reverse=True)[:20]
    if len(ps) < 10:
        return None
    return ps[len(ps) // 2]


def monsoon(stations):
    """(符合的測站數, 北東半部測站數, 平均風向, 最大陣風, 站名)；樣本不足回 None。"""
    grp = [s for s in stations if s.get("wdir") is not None and s.get("wind") is not None
           and (s["lat"] >= 24.2 or s["lon"] >= 121.2)]
    if len(grp) < NE_MIN_STATIONS:
        return None
    hit = [s for s in grp if northerly(s["wdir"]) and s["wind"] >= 3]
    if len(hit) / len(grp) < NE_SHARE:
        return None
    x = sum(s["wind"] * math.sin(math.radians(s["wdir"])) for s in hit)
    y = sum(s["wind"] * math.cos(math.radians(s["wdir"])) for s in hit)
    mean = math.degrees(math.atan2(x, y)) % 360
    g = max((s for s in hit if s.get("gust") is not None), key=lambda s: s["gust"], default=None)
    return len(hit), len(grp), mean, (g["gust"] if g else None), (g["name"] if g else None)


def _series(hourly, name, key):
    out = []
    for r in (hourly or {}).get(name, []):
        try:
            out.append((datetime.fromisoformat(r["t"]), r.get(key), r.get("end")))
        except (KeyError, TypeError, ValueError):
            pass
    return sorted(out, key=lambda x: x[0])


def _f(v):
    try:
        return None if v in (None, "-", "") else float(v)
    except (TypeError, ValueError):
        return None


def _hr(t):
    return f"{t.hour:02d}"


def forecast_facts(hourly, now, horizon=24):
    """竹東逐時預報 → 判讀要用的事實（都限未來 horizon 小時內）：風向轉折、升降溫、降雨時間窗、濕度、天氣。"""
    end = now + timedelta(hours=horizon)
    dirs = [(t, wind_deg(v)) for t, v, _ in _series(hourly, "風向", "WindDirection") if now - timedelta(hours=1) <= t <= end]
    dirs = [(t, d) for t, d in dirs if d is not None]
    temps = [(t, _f(v)) for t, v, _ in _series(hourly, "溫度", "Temperature") if now - timedelta(hours=1) <= t <= end]
    temps = [(t, v) for t, v in temps if v is not None]
    pops = []
    for t, v, e in _series(hourly, "3小時降雨機率", "ProbabilityOfPrecipitation"):
        v = _f(v)
        if v is None:
            continue
        te = datetime.fromisoformat(e) if e else t + timedelta(hours=3)
        if te > now and t <= end:
            pops.append((t, te, v))
    rhs = [_f(v) for t, v, _ in _series(hourly, "相對濕度", "RelativeHumidity") if now <= t <= now + timedelta(hours=12)]
    rhs = [v for v in rhs if v is not None]
    wxs = [str(v) for t, v, _ in _series(hourly, "天氣現象", "Weather") if v and now - timedelta(hours=3) <= t <= now + timedelta(hours=12)]
    f = {"temps": temps, "dirs": dirs, "pops": pops, "rh": (sum(rhs) / len(rhs)) if rhs else None, "wx": wxs}
    # 風向由非偏北轉偏北（鋒面／冷空氣前緣）與由偏北轉東～南（高壓東移）
    f["to_north"] = next((t for t, d in dirs[1:] if northerly(d) and not northerly(dirs[0][1])), None) if len(dirs) >= 3 else None
    f["to_east"] = next((t for t, d in dirs[1:] if 100 < d <= 225 and northerly(dirs[0][1])), None) if len(dirs) >= 3 else None
    return f


def sentence_high(hp, mon, f):
    """1 冷高壓：東移回暖優先於偏強（同一時刻兩者互斥）。"""
    t = f.get("to_east")
    if t is not None and (mon or (hp is not None and hp >= HP_MID)):
        before = [v for tt, v in f["temps"] if tt < t]
        after = [v for tt, v in f["temps"] if t <= tt <= t + timedelta(hours=9)]
        if before and after and max(after) - before[-1] >= 3:
            d = next(d for tt, d in f["dirs"] if tt == t)
            return f"高壓東移回暖：{hour_word(t)}風向轉{bearing_name(d)}，升溫 {round(max(after) - before[-1])}°"
        return None
    if hp is not None and hp >= HP_STRONG and mon:
        return f"冷高壓偏強：氣壓 {hp:.0f} hPa、{bearing_name(mon[2])}風"
    return None


def wet_cold(peak, word=None, rained=False):
    """判讀句能不能寫濕冷（任務 20270102-03）：夜雨實測，或降雨機率 ≥ insights.WET_POP；
    竹苗格是乾冷／寒冷（乾濕未定）時不寫，不和格子矛盾。"""
    if word in ("乾冷", "寒冷"):
        return False
    return rained or peak >= insights.WET_POP


def sentence_front(overview, f, now, word=None, rained=False):
    """2 鋒面通過：概況沒提「鋒面」不講。時間窗取降雨機率 ≥50% 的連續時段；沒有就用風向轉北時刻。"""
    if "鋒面" not in (overview or ""):
        return None
    wet = [(a, b, p) for a, b, p in f["pops"] if p >= 50]
    shift = f.get("to_north")
    drop = None
    if shift:
        before = [v for t, v in f["temps"] if t < shift]
        after = [v for t, v in f["temps"] if shift <= t <= shift + timedelta(hours=6)]
        if before and after and before[-1] - min(after) >= 2:
            drop = round(before[-1] - min(after))
    if wet:
        a, b = wet[0][0], wet[0][1]
        for x, y, _ in wet[1:]:
            if x <= b:
                b = max(b, y)
        peak = max(p for _, _, p in wet)
        extra = "、風向轉北" if shift and a - timedelta(hours=3) <= shift <= b else ""
        # 未達濕冷門檻：只講降雨；有實際降溫依據才寫「轉冷」
        label = "轉濕冷" if wet_cold(peak, word, rained) else ("轉冷、留意降雨" if drop else "、留意降雨")
        return f"鋒面通過{label}：{_hr(max(a, now))}–{_hr(b)} 時，降雨機率 {peak:.0f}%{extra}"
    if shift and drop:
        return f"鋒面通過轉冷：{_hr(shift)} 時前後風向轉北，降溫 {drop}°"
    return None


def sentence_windward(mon, windward_pop, label="北桃"):
    """3 東北季風迎風面短暫雨：偏北風測站比例達標、平均風向落在東北（10–80°），迎風面降雨機率 30–69%。"""
    if not mon or windward_pop is None or not (10 <= mon[2] <= 80):
        return None
    if 30 <= windward_pop < 70:
        return f"東北季風迎風面短暫雨：{label}降雨機率 {windward_pop:.0f}%、{mon[0]} 站偏北風"
    return None


def sentence_dry(f, skip):
    """4 乾冷轉晴：未來 12 小時降雨機率 ≤20%、平均濕度 ≤75%、24 小時內最低溫 ≤16°（竹東本地值）、預報有晴。"""
    if skip or not f["pops"] or f["rh"] is None or not f["temps"]:
        return None
    p12 = max(p for a, b, p in f["pops"] if a <= (f["pops"][0][0] + timedelta(hours=9)))
    lo = min(v for _, v in f["temps"])
    if p12 <= 20 and f["rh"] <= 75 and lo <= 16 and any("晴" in w for w in f["wx"]):
        return f"乾冷轉晴：降雨機率 {p12:.0f}%、濕度 {f['rh']:.0f}%、低溫 {lo:.0f}°"
    return None


def cold_wave_lines(mon, hp, f, word=None, rained=False):
    """寒流等級（任務 20261227-01）：第一行只講判讀、不放數字（溫度與降雨已在結論與六區）；
    氣壓等依據退到第二行。沒有任何事實可講就回空清單，沿用一般判讀。"""
    facts_ = []
    if mon and 10 <= mon[2] <= 80:
        facts_.append("偏北風持續送冷空氣")
    p12 = [p for a, _, p in f["pops"] if a <= f["pops"][0][0] + timedelta(hours=9)] if f["pops"] else []
    if p12 and max(p12) >= 50:
        facts_.append("有雨濕冷" if wet_cold(max(p12), word, rained) else "留意降雨")
    elif p12 and max(p12) <= 20 and f["rh"] is not None and f["rh"] <= 75:
        facts_.append("空氣偏乾")
    if f["temps"] and min(f["temps"], key=lambda x: x[1])[0].hour <= 8:
        facts_.append("清晨最冷")
    if not facts_:
        return []
    out = ["寒流影響：" + "、".join(facts_)]
    proof = ([f"氣壓 {hp:.0f} hPa"] if hp is not None else []) + ([f"{mon[0]} 站偏北風"] if mon else [])
    if proof:
        out.append("依據：" + "、".join(proof))
    return out


def judge(stations, hourly, overview, now, obs_time=None, windward_pop=None, cold_wave=False,
          word=None, rained=False):
    """回傳判讀句清單（依優先順序）。測站資料超過 2 小時沒更新或抓取時間未知就不用氣壓與風；每句帶依據數字，沒依據不生成。"""
    fresh = bool(stations) and obs_time is not None and now - obs_time <= STALE
    mon = monsoon(stations) if fresh else None
    hp = high_pressure(stations) if fresh else None
    f = forecast_facts(hourly, now)
    if cold_wave:
        lines = cold_wave_lines(mon, hp, f, word, rained)
        if lines:
            return lines
    out = []
    high = sentence_high(hp, mon, f)
    front = sentence_front(overview, f, now, word, rained)
    wind = sentence_windward(mon, windward_pop)
    dry = sentence_dry(f, skip=bool(front or wind))
    for s in (high, front, wind, dry):
        if s:
            out.append(s)
    return out
