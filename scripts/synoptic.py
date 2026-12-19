"""地面圖「規則判讀」：只用測站實測（氣壓、風）與竹東逐時預報（風向、氣溫、降雨機率）依固定規則組句。
不是人工判讀。沒有資料支持的句子就不講；冷高壓「位置」只能由風向粗估方位（不是中心座標）。
介面：judge(stations, hourly, overview, now) → 句子清單（可能為空）。"""
import math
import re
from datetime import datetime, timedelta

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


def front_timing(hourly, now, front_word):
    """竹東預報：未來 24 小時內風向轉偏北、氣溫回落的時間；雨勢減弱時間。回 (轉向句, 離開句)，沒有就 None。"""
    def series(name, key):
        out = []
        for r in (hourly or {}).get(name, []):
            try:
                out.append((datetime.fromisoformat(r["t"]), r.get(key)))
            except (KeyError, TypeError, ValueError):
                pass
        return sorted(out)
    dirs = [(t, wind_deg(v)) for t, v in series("風向", "WindDirection") if t >= now - timedelta(hours=1)]
    dirs = [(t, d) for t, d in dirs if d is not None and t <= now + timedelta(hours=24)]
    temps = [(t, float(v)) for t, v in series("溫度", "Temperature") if v is not None]
    shift = None
    if len(dirs) >= 3 and not northerly(dirs[0][1]):
        for t, d in dirs[1:]:
            if northerly(d):
                shift = t
                break
    cool = None
    if shift:
        before = [v for t, v in temps if t <= shift]
        after = [v for t, v in temps if shift < t <= shift + timedelta(hours=6)]
        if before and after and before[-1] - min(after) >= 2:
            cool = round(before[-1] - min(after))
    shift_text = None
    if shift:
        shift_text = f"竹東預報{hour_word(shift)}風向轉偏北" + (f"、氣溫約降 {cool}°" if cool else "") + (f"，{front_word}預估此時通過" if front_word else "，冷空氣預估此時抵達")
    pops = [(t, v) for t, v in series("3小時降雨機率", "ProbabilityOfPrecipitation") if t >= now - timedelta(hours=3)]
    leave = None
    nums = [(t, float(v)) for t, v in pops if v not in (None, "-")]
    peak = max((i for i, (t, v) in enumerate(nums) if v >= 60), default=None)
    if peak is not None and peak + 1 < len(nums) and nums[peak + 1][1] <= 30:
        leave = f"雨區預估{hour_word(nums[peak + 1][0])}後減弱"
    return shift_text, leave


def judge(stations, hourly, overview, now, obs_time=None):
    """回傳判讀句清單。測站資料超過 2 小時沒更新就不講氣壓與風；每句都要有資料才出現。"""
    out = []
    fresh = bool(stations) and obs_time is not None and now - obs_time <= STALE   # 不知道抓取時間就不當現況
    text = overview or ""
    front_word = "鋒面" if "鋒面" in text else ""
    mon = monsoon(stations) if fresh else None
    hp = high_pressure(stations) if fresh else None
    if hp is not None and hp >= HP_MID:
        level = "偏強" if hp >= HP_STRONG else "中等"
        pos = f"，風向反推約在台灣{bearing_name(mon[2] - 90)}方" if mon else ""
        word = "冷氣團" if hp >= HP_STRONG and mon else "冷高壓"
        out.append(f"{word}{level}（氣壓約 {hp:.0f} hPa）{pos}")
    if mon:
        k, n, _, gust, name = mon
        s = f"東北季風影響：北東部 {k}/{n} 站吹偏北風"
        if gust is not None and gust >= 10:
            s += f"，{'強' if gust >= GUST_STRONG else ''}陣風最大 {gust:.0f} m/s"
        out.append(s)
    shift_text, leave = front_timing(hourly, now, front_word)
    if shift_text:
        out.append(shift_text)
    if leave:
        out.append(leave)
    return out
