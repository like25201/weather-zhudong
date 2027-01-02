#!/usr/bin/env python3
"""天氣早報：六區彙整、產圖、LINE 推圖。
用法: morning.py need|build <輸出目錄> <狀態目錄>   或   morning.py push <狀態目錄>
環境變數 MORNING_MODE: auto（排程）/ preview（只產圖）/ send（立刻產圖並傳送）"""
import hashlib
import json, math, os, re, shutil, sys, urllib.error, urllib.parse, urllib.request, uuid
from datetime import datetime, time as clock, timedelta

import feel
import fetch
import insights
import notify
import scene
import synoptic
import warning_charts

START, FALLBACK, END = clock(5, 40), clock(6, 10), clock(8, 0)   # 開始、不再等雨量圖、放棄
BASELINE_END = clock(12, 0)   # 中午前產的才能當「今天高低溫」基準；之後預報只剩下午以後的時段

REGIONS = warning_charts.REGIONS      # 六區定義單一來源
PERIODS = [(6, 12), (12, 18), (18, 24)]
BG, CARD, INK, SUB, LINE, BLUE, TEAL = "#F2F5FB", "#FFFFFF", "#142038", "#55627D", "#D9E1EF", "#1747A6", "#0891B2"


def county_summary(el, day):
    """el: fetch.town_forecast 格式。day: 'YYYY-MM-DD'。回傳 (低溫, 高溫, [早,中,晚 降雨機率], 天氣文字清單)。"""
    def rows(name, key):
        for r in el.get(name, []):
            t = r.get("t") or ""
            if t.startswith(day) and r.get(key) is not None:
                yield int(t[11:13]), r[key]
    temps = [float(v) for h, v in rows("溫度", "Temperature") if h >= 6]
    pops = []
    for a, b in PERIODS:
        got = [int(v) for h, v in rows("3小時降雨機率", "ProbabilityOfPrecipitation") if a <= h < b]
        pops.append(max(got) if got else None)
    wx = [v for h, v in rows("天氣現象", "Weather") if h >= 6]
    rhs = [float(v) for h, v in rows("相對濕度", "RelativeHumidity") if 6 <= h < 18]   # 白天（6–18 時）平均
    return (min(temps) if temps else None, max(temps) if temps else None, pops, wx,
            mean(rhs))


def period_label(start, end):
    """綜合描述的有效時段 → 短標籤；時間讀不出來回 None（呼叫端就不顯示機率）。"""
    try:
        s, e = datetime.fromisoformat(start), datetime.fromisoformat(end)
    except (TypeError, ValueError):
        return None
    if e <= s:
        return None
    if (s.hour, e.hour) == (6, 18) and (e - s) == timedelta(hours=12):
        return "白天"
    if (s.hour, e.hour) == (18, 6) and (e - s) == timedelta(hours=12):
        return "晚上至清晨"
    return f"{s:%H}–{e:%H}時"


def label_overview_pop(text, start, end):
    """概況文字裡的「降雨機率 N%」補上時段（例：新竹縣白天降雨機率20%）。
    查不到有效時段就整句拿掉，不猜時段。"""
    label = period_label(start, end)
    if label:
        return re.sub(r"降雨機率\s*(?:為)?\s*(\d+)\s*%", lambda m: f"{label}降雨機率{m.group(1)}%", text)
    return re.sub(r"降雨機率[^。]*。?", "", text)


def county_overview(data, day, county="新竹縣"):
    """氣象署預報裡的「天氣預報綜合描述」文字（今天最早一段）。抓不到就回 None，早報照做、不放概況。"""
    for r in data.get(county, {}).get("天氣預報綜合描述", []):
        t, text = r.get("t") or "", r.get("WeatherDescription")
        if t.startswith(day) and text:
            # 氣溫以下方各區數字為準：原文是單一縣市的溫度，會和區域平均對不上，所以拿掉
            text = re.sub(r"(?:溫度|氣溫)[^。]*。?", "", text).strip()
            text = label_overview_pop(text, t, r.get("end")).strip()
            if text:
                return f"{county}：{text}"
    return None


def mean(vals):
    vals = [v for v in vals if v is not None]
    return sum(vals) / len(vals) if vals else None


def span(lows, highs):
    """區內縣市的 (最低溫最小值, 最高溫最大值)，四捨五入；沒資料回 None。各區早晚報與網站圖共用（任務 20261227-01）。"""
    lows, highs = [v for v in lows if v is not None], [v for v in highs if v is not None]
    return (round(min(lows)) if lows else None, round(max(highs)) if highs else None)


def span_log(summaries):
    """每區一行：最低/最高值、來自哪個縣市、各縣市原值（瓜瓜 2026-12-27：合併後用 Actions log 核對）。"""
    show = lambda v: "缺" if v is None else f"{v:g}"
    out = []
    for name, counties_ in REGIONS:
        got = {c: summaries[c] for c in counties_ if c in summaries}
        lows = [(g[0], c) for c, g in got.items() if g[0] is not None]
        highs = [(g[1], c) for c, g in got.items() if g[1] is not None]
        lo = "最低 {0:g}（{1}）".format(*min(lows, key=lambda x: x[0])) if lows else "最低 缺"
        hi = "最高 {0:g}（{1}）".format(*max(highs, key=lambda x: x[0])) if highs else "最高 缺"
        each = "、".join(f"{c} {show(g[0])}/{show(g[1])}" for c, g in got.items()) or "無"
        out.append(f"{name}：{lo}、{hi}；各縣市 {each}")
    return out


def regions(summaries):
    """summaries: {縣市: county_summary}。溫度＝區內最低到最高（不平均，低溫不被吃掉）；
    降雨機率＝區內各縣市最高（任務 20261229-01，圖上標「區內最高」）；濕度＝各縣市白天（6–18 時）平均再取平均；缺資料回 None，不補值。"""
    out = []
    for name, counties in REGIONS:
        got = [summaries[c] for c in counties if c in summaries]
        lo, hi = span([g[0] for g in got], [g[1] for g in got])
        pops = []
        for i in range(3):
            pops.append(max((g[2][i] for g in got if g[2][i] is not None), default=None))
        rh = mean(g[4] for g in got if len(g) > 4)
        out.append({"name": name, "lo": lo, "hi": hi,
                    "pops": pops, "wx": [w for g in got for w in g[3]], "rh": rh,
                    "count": sum(g[1] is not None for g in got), "total": len(counties)})
    return out


def kind(r):
    """圖示。濕冷／濕涼的區不配太陽（任務 20270101-01：圖示、體感詞、判讀同一結論）。"""
    k = _sky_kind(r)
    if k in ("sun", "suncloud", "sunrain") and r.get("lo") is not None and phrase(r) in ("濕冷", "濕涼"):
        return "rain" if k == "sunrain" else "cloud"
    return k


def _sky_kind(r):
    if not r["wx"] and all(p is None for p in r["pops"]):
        return None
    peak = max((p for p in r["pops"] if p is not None), default=0)
    share = lambda c: sum(c in w for w in r["wx"]) / max(1, len(r["wx"]))
    if peak >= 60:
        return "rain"
    if peak >= 40 or share("雨") >= 0.25:
        return "sunrain"
    if share("陰") > 0.5:
        return "cloud"
    return "sun" if share("晴") > 0.5 else "suncloud"


def rain_slots(r):
    """(天氣現象含「雨」的時段數, 總時段數)；區域的 wx 是各縣市各時段串起來的。"""
    wx = r.get("wx") or []
    return sum("雨" in w for w in wx), len(wx)


MERGED = ("中～嘉", "南高屏")   # 原「中～屏」拆成的兩格（非冷天濕冷另有門檻；晚報 log 另記降雨時段數）


def phrase(r):
    """各區格子的體感詞。冷天直接用三級詞（insights.LEVELS，任務 20270102-02，六區同一套）；
    其餘沿用原詞，高低差 ≥7° 寫「溫差稍大」；清晨 17–19°、白天 22–28°、濕度 <80% 寫「涼爽舒適」。"""
    base = insights.region_phrase(r)
    lo, hi, rh = r.get("lo"), r.get("hi"), r.get("rh")
    # 非冷天（15–17°）的合併格：濕度 ≥80% 且過半時段有雨才寫濕冷（任務 20261225-01）
    if base == "濕冷" and r.get("name") in MERGED and not insights.cold_day(lo, hi):
        wet, total = rain_slots(r)
        if not (rh is not None and rh >= 80 and wet * 2 > total):
            return "稍涼"
    if lo is None or hi is None or base in insights.LEVELS:
        return base
    peak = max((p for p in r.get("pops", []) if p is not None), default=0)
    if peak >= 40 or "雨" in " ".join(r.get("wx", [])) or lo <= 14 or lo >= 22:
        return base
    if hi - lo >= 7:
        return "溫差稍大"
    if 17 <= lo <= 19 and 22 <= hi <= 28 and rh is not None and rh < 80:
        return "涼爽舒適"
    return base


# 夜裡降雨觀測（任務 20270101-01）：雨量站過去 6 小時累積
NIGHT_MM = 0.5                 # 單站達此量才算有雨
NIGHT_SHARE = 1 / 3            # 區內有雨測站比例
HOME_KM, HOME_MIN = 10, 3      # 竹苗另看竹東周邊：10 公里內至少 3 站、半數以上有雨
OBS_MAX_AGE = timedelta(hours=2)


def night_rain(section, now):
    """obs.json 的 rain 段 → {區名: (是否有雨, 有雨站數, 站數, 竹東周邊有雨站數, 周邊站數)}。
    只在清晨有意義（經 night_record 取用）。觀測抓不到、沿用舊資料或超過 2 小時回 {}，不猜。"""
    try:
        if not section.get("ok") or section.get("stale") or now - datetime.fromisoformat(section["fetched"]) > OBS_MAX_AGE:
            return {}
        rows = [(s, s["h6"]) for s in section["data"]
                if isinstance(s.get("h6"), (int, float)) and s.get("time")
                and now - datetime.fromisoformat(s["time"]) <= OBS_MAX_AGE]
    except (AttributeError, KeyError, TypeError, ValueError):
        return {}
    out = {}
    for name, counties_ in REGIONS:
        got = [(s, v) for s, v in rows if (s.get("county") or "").replace("台", "臺") in counties_]
        if not got:
            continue
        hit = sum(v >= NIGHT_MM for _, v in got)
        near = [v for s, v in got if name == "竹、苗" and s.get("km") is not None and s["km"] <= HOME_KM]
        near_hit = sum(v >= NIGHT_MM for v in near)
        wet = hit >= len(got) * NIGHT_SHARE or (len(near) >= HOME_MIN and near_hit * 2 >= len(near))
        out[name] = (wet, hit, len(got), near_hit, len(near))
    return out


def night_record(section, state, now):
    """今天的夜雨判定。「過去 6 小時」只有在清晨（END 之前）才涵蓋夜裡；之後重建沿用早上記在
    state 的判定，不拿白天的累積量洗掉（任務 20270101-02）。清晨這輪觀測抓不到也沿用當天已記的。
    當天沒記過就回 {}（改走代理判定），不猜。"""
    saved = (state or {}).get("night_rain") or {}
    kept = (saved.get("regions") or {}) if saved.get("date") == now.date().isoformat() else {}
    if now.time() < END:
        return night_rain(section, now) or kept
    return kept


# 清晨之後重建時，沿用早上這幾項（連同六區 regs：各時段雨率、高低溫、體感詞依據）
SNAP_KEYS = ("headline", "home", "duration", "judgement", "sketch")


def morning_snapshot(state, now):
    """08:00 起重建要沿用的早上早報內容（任務 20270101-02 追補）：下午抓到的預報已沒有清晨時段，
    重算會洗掉體感、低溫持續、早時段與雨率。清晨、或當天沒存過回 None，不猜。"""
    snap = (state or {}).get("morning_snap") or {}
    return snap if now.time() >= END and snap.get("date") == now.date().isoformat() else None


ALL_DAY_COLD = 15             # 竹東今天 6 時後最高溫 ≤ 此值 → 判讀用「全天」級用詞


def temp_trend(prev, today):
    """昨今竹苗 (低, 高) → (詞, 依據)；缺值回 (None, None)。低溫回升也算回溫，不只看高溫。"""
    if not prev or not today or None in (*prev, *today):
        return None, None
    lo, hi = today[0] - prev[0], today[1] - prev[1]
    say = lambda name, d: f"{name}較昨{'升' if d > 0 else '降'}{abs(d):g}°"
    if lo >= 2 and hi <= -2:
        return "清晨回溫、白天轉涼", f"{say('低溫', lo)}、{say('高溫', hi)}"
    if lo <= -2 and hi >= 2:
        return "日夜溫差變大", f"{say('低溫', lo)}、{say('高溫', hi)}"
    if max(lo, hi) >= 2:
        return "氣溫回升", say("低溫", lo) if lo >= hi else say("高溫", hi)
    if min(lo, hi) <= -2:
        return "氣溫下降", say("低溫", lo) if lo <= hi else say("高溫", hi)
    return "氣溫變化小", "高低溫和昨天差不到2°"


def overview_lines(hourly, day, prev, today, word=None, felt=None, rained=False):
    """早報概況判讀（任務 20261229-01）：回 [判讀句, 依據句]，只用管線真實欄位（昨今竹苗高低溫、
    竹東逐時的氣溫／降雨機率／濕度），不講地面天氣系統。能講的事實不到兩項就回 []。"""
    sec = hourly or {}
    if not sec.get("ok") or sec.get("stale"):
        return []

    def vals(element, key):
        out = []
        for row in (sec.get("data") or {}).get(element, []):
            t, v = row.get("t") or "", insights._num(row.get(key))
            if t.startswith(day) and v is not None and int(t[11:13]) >= 6:
                out.append((int(t[11:13]), v))
        return out

    temps = [v for _, v in vals("溫度", "Temperature")]
    pops = vals("3小時降雨機率", "ProbabilityOfPrecipitation")
    rhs = [v for _, v in vals("相對濕度", "RelativeHumidity")]
    trend, change = temp_trend(prev, today)
    peak = max((v for _, v in pops), default=None)
    rh = round(sum(rhs) / len(rhs)) if rhs else None
    all_day = len(pops) >= 5 and all(v >= 50 for _, v in pops)      # 3 小時一格、6–24 時至少 5 格

    if temps and max(temps) <= ALL_DAY_COLD:
        # 任務 20270101-01：整天冷不能只寫「偏涼」。用詞跟竹苗格同一結論，依據分兩行
        # 任務 20270102-03：跟竹苗格同一套三級；「全天寒冷」只留給乾濕未定，且依據行要寫明
        unsure = word not in ("濕冷", "乾冷")
        cold = "全天寒冷" if unsure else f"全天{word}"
        first = "、".join(x for x in (change, f"氣溫{min(temps):g}–{max(temps):g}°",
                                     None if felt is None else f"體感{felt}°") if x)
        second = "、".join(x for x in ("乾濕未定" if unsure else None,   # 放最前面，圖上裁尾段也不會掉
                                      "夜裡雨量站有雨" if rained else None,
                                      None if peak is None else f"雨{peak:g}%",
                                      None if rh is None else f"濕度{rh}%") if x)
        head = "竹東" + (f"{trend}，" if trend and trend != "氣溫變化小" else "") + cold
        return [head, "依據：" + first] + (["另：" + second] if second else [])

    parts, proof = [], []
    if trend:
        parts.append(trend)
        proof.append(change)
    if rh is not None and rh >= 80:
        parts.append(("但" if trend == "氣溫回升" else "") + "水氣多")
    if temps and peak is not None:
        cool = max(temps) <= 22 or min(temps) <= 14
        if peak >= 50:
            # 寫濕冷和寒流／鋒面判讀同一條件（任務 20270102-03）；「全天」另要每一格都達門檻
            if cool and synoptic.wet_cold(peak, word, rained):
                whole = all_day and min(v for _, v in pops) >= insights.WET_POP
                parts.append("全天濕冷" if whole else "有雨時濕冷")
            else:
                parts.append("留意降雨")
        elif word == "濕冷":
            parts.append("濕冷")
        elif cool:
            parts.append("偏涼")
    if len(parts) < 2:
        return []
    if peak is not None:
        proof.append(f"雨{peak:g}%")
    if rh is not None:
        proof.append(f"濕度{rh}%")
    return ["竹東" + "，".join(parts), "依據：" + "、".join(proof)]

def font(size, weight="Regular"):
    from PIL import ImageFont
    return ImageFont.truetype(f"/usr/share/fonts/opentype/noto/NotoSansCJK-{weight}.ttc", size, index=3)


INK2, GRAY, HEAD, PANEL, PILL, RED, BAR, OUT = "#45494D", "#6E767B", "#626C72", "#EFEFF1", "#6B777E", "#D8674F", "#3B8FD0", "#4A5273"
# 原圖裁切範圍（比例）；長寬比不符預期就整張放，避免來源改版後裁錯
UP = 130                                 # 上半部加高，讓雨量圖放大、左欄示意圖佔滿整欄
BAR_STEP, BAR_HALF = 44, 20            # 長條中心間距／半寬：條寬 40、間隙 4，三條成一組（六欄每欄 180px）
JUDGE_PT, JUDGE_LINE = 24, 30            # 判讀字級／行高（≥ 分布圖柱上數字 24pt）
JUDGE_MAX = 3                            # 判讀最多三行、一行一句（20261229-01 加概況判讀＋依據兩行）
LIGHT_MM, LONG_POP = 15, 60              # 估計最大雨量 <15mm 且竹苗三時段都 ≥60% →「雨量不大、但下得久」
GROUP_HALF = BAR_STEP + BAR_HALF + 6    # 一組的半寬（含刻度線／底線兩端）= 70
SW = 680                                 # 左側（地面圖）寬度
SURF_K = SW / 744                        # 相對舊版 744 寬的縮放
SURF_H = round(610 * SURF_K)             # 地面圖高度（維持原長寬比）
LAYOUT = hashlib.md5(open(__file__, "rb").read() + open(scene.__file__, "rb").read()).hexdigest()[:8]   # 程式一改，當天已產好的舊版早報就會自動重做
SURFACE_RATIO, SURFACE_CROP, SURFACE_STAMP = 1.37, (0.27, 0.36, 0.67, 0.81), (0.784, 0.0, 1.0, 0.115)
RAIN_RATIO, RAIN_CROP = 0.83, (0.295, 0.12, 0.90, 0.955)
# 氣象署原圖上要蓋掉的部分（比例）：離島小框、數字色階、單位字樣
RAIN_BLANK = [(0.0, 0.11, 0.41, 0.45), (0.835, 0.45, 1.0, 0.945), (0.74, 0.935, 1.0, 0.975)]
# 色階由弱到強（沿用氣象署用色），文字標在對應色塊旁
SCALE = ["#9BFFFF", "#00CFFF", "#0198FF", "#0165FF", "#309901", "#32FF00", "#F8FF00", "#FFCB00",
         "#FF9A00", "#FA0300", "#CC0003", "#A00000", "#98009A", "#C304CC", "#F805F3", "#FECBFF"]
WORDS = [("微", 0), ("少", 3), ("中", 7), ("多", 10), ("強", 14)]


ICON_H = 124                             # 六區圖示高度上限（太陽圖示 120）


def icon(img, x, y, k):
    """原創線條圖示。不論哪一種，外框都以 (x, y) 置中、高度不超過 ICON_H，六區才會齊高。"""
    from PIL import Image, ImageDraw
    if k is None:
        return
    layer = Image.new("RGBA", (240, 260), (0, 0, 0, 0))
    _shape(ImageDraw.Draw(layer), 120, 140, k)
    art = layer.crop(layer.getbbox())
    if art.height > ICON_H:
        art = art.resize((round(art.width * ICON_H / art.height), ICON_H), Image.LANCZOS)
    img.paste(art, (x - art.width // 2, y - art.height // 2), art)


def _shape(d, x, y, k):
    if k != "cloud" and k != "rain":
        sx, sy, rad = (x, y, 40) if k == "sun" else (x - 22, y - 30, 32)
        for i in range(12):
            a = math.radians(i * 30)
            d.line([sx + math.cos(a) * (rad + 8), sy + math.sin(a) * (rad + 8),
                    sx + math.cos(a) * (rad + 20), sy + math.sin(a) * (rad + 20)], fill=OUT, width=4)
        d.ellipse([sx - rad, sy - rad, sx + rad, sy + rad], fill="#F7C46C", outline=OUT, width=5)
    if k == "sun":
        return
    shapes = [(x - 70, y - 14, x - 6, y + 42), (x - 36, y - 46, x + 38, y + 30), (x + 6, y - 20, x + 72, y + 42), (x - 40, y, x + 40, y + 42)]
    for grow, color in ((0, OUT), (-6, "#FFFFFF")):
        for x0, y0, x1, y1 in shapes:
            d.ellipse([x0 - grow, y0 - grow, x1 + grow, y1 + grow], fill=color)
    if k in ("rain", "sunrain"):
        for dx in (-33, -11, 11, 33):
            d.line([x + dx + 6, y + 56, x + dx - 4, y + 88], fill=OUT, width=5)
            d.line([x + dx - 7, y + 97, x + dx - 8, y + 101], fill=BAR, width=6)


def clean_rain(m):
    """海面淡藍改白、蓋掉小框與原色階。降雨顏色不動。"""
    from PIL import ImageChops, ImageDraw, Image
    w, h = m.size
    sea = m.getpixel((int(w * 0.5), int(h * 0.14)))
    diff = ImageChops.difference(m, Image.new("RGB", m.size, sea)).split()
    near = ImageChops.lighter(ImageChops.lighter(diff[0], diff[1]), diff[2]).point(lambda v: 255 if v <= 10 else 0)
    if min(sea) > 215:                    # 取樣點確實是淡色底才替換
        m.paste((255, 255, 255), mask=near)
    d = ImageDraw.Draw(m)
    for x0, y0, x1, y1 in RAIN_BLANK:
        d.rectangle([int(w * x0), int(h * y0), int(w * x1), int(h * y1)], fill="#FFFFFF")
    return m


def stylize_surface(m):
    """地面天氣圖改成柔和手繪風：地形與海面壓成灰藍底，等壓線淡化成白線，鋒面與高低壓用粗實色。
    P1-3：降低淡化強度（Color enhance 0.3→0.5、blend 0.4→0.25、對比 0.9→0.95），
    保留等壓線可讀性，台灣輪廓與鋒面不再糊成一團。"""
    from PIL import ImageChops, ImageEnhance, ImageFilter, Image
    base = Image.blend(ImageEnhance.Color(m).enhance(0.5), Image.new("RGB", m.size, "#E4EAEE"), 0.25)   # 保留海岸線與地形，顏色壓淡
    base = ImageEnhance.Contrast(base).enhance(0.95).filter(ImageFilter.GaussianBlur(0.7))
    h, sat, v = m.convert("HSV").split()
    band = lambda ch, lo, hi: ch.point(lambda x: 255 if lo <= x <= hi else 0)
    strong = ImageChops.multiply(band(sat, 135, 255), band(v, 110, 255))
    blue = ImageChops.multiply(strong, band(h, 140, 195))
    red = ImageChops.multiply(strong, ImageChops.lighter(band(h, 0, 12), band(h, 240, 255)))
    yellow = ImageChops.multiply(strong, band(h, 28, 55))
    thick = lambda mask, n: mask.filter(ImageFilter.MaxFilter(n))
    base.paste(Image.new("RGB", m.size, "#FFFFFF"), mask=yellow.filter(ImageFilter.GaussianBlur(0.6)).point(lambda x: x * 4 // 5))
    base.paste(Image.new("RGB", m.size, "#3F78C2"), mask=thick(blue, 3))
    base.paste(Image.new("RGB", m.size, "#D8553F"), mask=thick(red, 3))
    return base


def legend(d, x, bottom):
    step = 17
    for i, c in enumerate(SCALE):
        d.rectangle([x, bottom - (i + 1) * step, x + 18, bottom - i * step], fill=c)
    for word, i in WORDS:
        d.text((x + 38, bottom - i * step - step / 2), word, font=font(28), fill=INK2, anchor="mm")


# P1-2：雨勢五級（本站自訂分級，只加圖例與摘要，不改原圖填色）。
# 閾值是「12 小時累積雨量 mm」：微 0.5–5、少 5–15、中 15–30、多 30–50、強 >50。
# 與 F-D0047 降雨機率交叉驗證的提醒：機率高不代表雨量大，兩者要分開看。
RAIN_LEVELS = [
    ("微", 0.5, 5, "#00CFFF", "0.5–5mm"),
    ("少", 5, 15, "#309901", "5–15mm"),
    ("中", 15, 30, "#FFCB00", "15–30mm"),
    ("多", 30, 50, "#CC0003", "30–50mm"),
    ("強", 50, None, "#C304CC", ">50mm"),
]
# 原圖色階 SCALE（16 色）對應的 12h 累積雨量下限（mm），最後一格為 ≥200mm。
# 只用來從圖上顏色「估」今日最大雨量（見 rain_max_from_image），不是精確量測。
SCALE_MM = [0.5, 1, 2, 5, 10, 15, 20, 30, 40, 50, 70, 90, 110, 130, 150, 200]


def rain_level(mm):
    """雨量 mm → 五級名稱。mm 為 None 或 <0.5 回 None（幾乎無雨，不分級）。"""
    if mm is None or mm < 0.5:
        return None
    for name, lo, hi, _c, _t in RAIN_LEVELS:
        if hi is None or mm < hi:
            return name
    return "強"


def rain_levels_legend(d, x, y):
    """右上雨勢圖的五級圖例：色塊＋mm 數字（窄版，不壓到台灣；等級名稱與範圍對照見摘要行）。"""
    d.text((x, y + 8), "mm", font=font(18), fill=INK2, anchor="lm")
    for i, (_name, _lo, _hi, color, rng) in enumerate(RAIN_LEVELS):
        yy = y + 22 + i * 30
        d.rectangle([x, yy, x + 20, yy + 20], fill=color, outline="#FFFFFF", width=2)
        d.text((x + 26, yy + 10), rng.replace("mm", ""), font=font(18), fill=INK2, anchor="lm")


def _nearest_scale_index(rgb):
    """把一個像素顏色對到最接近的 SCALE 色，回傳色階 index；差太遠回 None。
    門檻用「任一色版差距 ≤48」：白色底（與最淺的 #FECBFF 綠版差 52）不會被誤認成最強雨量；
    另外三色版都 ≥200 的近白像素一律視為底色（最淺的 #FECBFF 本身就是近白，邊緣混色也一樣）。"""
    if min(rgb) >= 200:
        return None
    def hx(c):
        return int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)
    best, best_d = None, None
    for i, c in enumerate(SCALE):
        cr = hx(c)
        dd = sum((a - b) ** 2 for a, b in zip(rgb, cr))
        if best_d is None or dd < best_d:
            best, best_d = i, dd
    if best is None:
        return None
    cr = hx(SCALE[best])
    if max(abs(a - b) for a, b in zip(rgb, cr)) > 48:
        return None
    return best


def rain_max_from_image(path):
    """從 12h QPF 原圖「估」今日最大雨量：取 RAIN_CROP 範圍內的像素，對到 SCALE 色階，
    取佔比 ≥0.1% 的最高一格的下限 mm；地區用四象限粗估（上=北、下=南、右=東）。
    這是圖色估計、僅供摘要參考，不是精確量測；圖不存在或讀不到就回 None（不報錯、不擋早報）。"""
    try:
        from PIL import Image
        with Image.open(path) as m:
            m = m.convert("RGB")
            w, h = m.size
            crop = m.crop((int(w * RAIN_CROP[0]), int(h * RAIN_CROP[1]),
                           int(w * RAIN_CROP[2]), int(h * RAIN_CROP[3])))
            crop = crop.resize((120, 90), Image.NEAREST)   # NEAREST：不混色，避免邊緣暈出不存在的色階
            counts = {}
            quad_counts = {}
            for yy in range(crop.height):
                for xx in range(crop.width):
                    idx = _nearest_scale_index(crop.getpixel((xx, yy)))
                    if idx is None:
                        continue
                    counts[idx] = counts.get(idx, 0) + 1
                    quad = ("北" if yy < crop.height // 2 else "南") + ("東" if xx >= crop.width // 2 else "部")
                    quad_counts.setdefault(idx, {}).setdefault(quad, 0)
                    quad_counts[idx][quad] += 1
            total = sum(counts.values())
            if not total:
                return None
            top = max((i for i, n in counts.items() if n >= total * 0.001), default=None)
            if top is None:
                return None
            quad = max(quad_counts[top].items(), key=lambda kv: kv[1])[0]
            region = {"北部": "北部", "北東": "東北部", "南部": "南部", "南東": "東南部"}.get(quad, quad)
            return {"mm": SCALE_MM[top], "level": rain_level(SCALE_MM[top]), "region": region}
    except Exception:
        return None


def rain_summary_text(est):
    """est: rain_max_from_image() 的回傳。→「今日累積雨量最大約 30mm（主要降雨區：北部）・雨勢：中」，est 為 None 回 None。"""
    if not est:
        return None
    level = f"・雨勢：{est['level']}" if est.get("level") else ""
    return f"今日累積雨量最大約 {est['mm']:g}mm（主要降雨區：{est['region']}）{level}"


# P1-3：概況關鍵詞標註（半自動）。預報綜合描述含關鍵詞才畫，否則留白，不硬畫。
SURFACE_KEYWORDS = ("東北季風", "鋒面")


def surface_annotations(overview):
    """overview 文字含哪些關鍵詞 → 回傳關鍵詞清單（順序固定），都沒有回 []。"""
    if not overview:
        return []
    return [k for k in SURFACE_KEYWORDS if k in overview]


NOTE_KEYWORDS = ("冷氣團", "冷高壓")


def surface_note(overview):
    """規則式判讀句（非人工）：只依預報綜合描述出現的關鍵詞組句，不推測冷高壓、鋒面的實際位置。
    都沒有關鍵詞回 None。"""
    if not overview:
        return None
    found = [k for k in SURFACE_KEYWORDS + NOTE_KEYWORDS if k in overview]
    if not found:
        return None
    return f"規則判讀，非人工：預報提及{'、'.join(found)}（箭頭為示意）"


def annotate_surface(d, overview):
    """在左上地面圖區畫關鍵詞標註：東北季風＝右上往台灣的箭頭＋文字；鋒面＝左上斜線＋三角＋文字。
    含關鍵詞才畫，否則留白。回傳畫了幾個標註。"""
    n = 0
    for kw in surface_annotations(overview):
        if kw == "東北季風":
            d.line([600, 130, 470, 250], fill="#0F766E", width=8)
            d.polygon([(470, 250), (500, 238), (492, 268)], fill="#0F766E")
            d.text((610, 118), "東北季風", font=font(26, "Bold"), fill="#0F766E", anchor="mm")
            n += 1
        elif kw == "鋒面":
            d.line([80, 170, 330, 260], fill="#D8553F", width=6)
            for tx, ty in ((140, 188), (210, 211), (280, 234)):
                d.polygon([(tx, ty), (tx + 18, ty + 6), (tx - 2, ty + 20)], fill="#D8553F")
            d.text((120, 150), "鋒面", font=font(26, "Bold"), fill="#D8553F", anchor="mm")
            n += 1
    return n


def fit(img, path, box, ratio, crop, stamp=None, clean=None):
    """裁切後等比放進 box。"""
    from PIL import Image
    m = Image.open(path).convert("RGB")
    w, h = m.size
    ok = abs(w / h - ratio) < 0.06
    orig = m
    if ok and clean:
        try:
            m = clean(m.copy())
        except Exception as e:             # 風格化失敗就用原圖，早報照做
            print("圖片處理失敗", type(e).__name__)
            m = orig
    part = m.crop((int(w * crop[0]), int(h * crop[1]), int(w * crop[2]), int(h * crop[3]))) if ok else m
    bw, bh = box[2] - box[0], box[3] - box[1]
    k = min(bw / part.width, bh / part.height)
    part = part.resize((round(part.width * k), round(part.height * k)), Image.LANCZOS)
    x, y = box[0] + (bw - part.width) // 2, box[1] + (bh - part.height) // 2
    img.paste(part, (x, y))
    if ok and stamp:                      # 保留原圖右上角的單位與時間標籤
        t = orig.crop((int(w * stamp[0]), int(h * stamp[1]), int(w * stamp[2]), int(h * stamp[3])))
        t = t.resize((220, round(220 * t.height / t.width)), Image.LANCZOS)
        img.paste(t, (box[2] - t.width, box[1]))


def _ratio(path):
    from PIL import Image
    with Image.open(path) as m:
        return m.width / m.height


def pill(d, x, y, text):
    f = font(34, "Bold")
    w = d.textlength(text, font=f) + 44
    d.rounded_rectangle([x, y, x + w, y + 58], 24, fill=PILL)
    d.text((x + w / 2, y + 29), text, font=f, fill="#FFFFFF", anchor="mm")


def wrap(d, text, f, width, max_lines):
    """依像素寬度折行，超過行數以「…」收尾。"""
    lines, cur = [], ""
    for ch in text:
        if d.textlength(cur + ch, font=f) > width:
            if ch in "。，、；：！？）" and len(cur) > 1:   # 標點不放行首：前一字一起移到下一行
                lines.append(cur[:-1])
                cur = cur[-1] + ch
                continue
            lines.append(cur)
            cur = ch
        else:
            cur += ch
    lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1][:-1] + "…"
    return [l for l in lines if l]


def fit_headline(d, text, max_width=1000):
    """結論行版面：字級不低於 22pt。一行放得下（22–25pt）就一行；否則優先在「。」斷成兩行
    （結論一行、雨勢摘要一行），再不行依寬度折行，最多縮到 20pt，不切字。
    資料本身沒被切：12/17、12/18 的句子完整，只是舊版為了塞一行縮到約 17pt，手機上像被截斷。
    回傳 (字級, [行...])，每行寬度 <= max_width（左右各留 40px）。"""
    for size in range(25, 21, -1):
        if d.textlength(text, font=font(size, "Bold")) <= max_width:
            return size, [text]
    clauses = [c for c in re.split(r"(?<=[；。])", text) if c]
    for size in (24, 22):
        f = font(size, "Bold")
        # 優先在「；」「。」處斷行（子句整段不拆開），兩行放得下才用
        packed, cur = [], ""
        for c in clauses:
            if cur and d.textlength(cur + c, font=f) > max_width:
                packed.append(cur)
                cur = c
            else:
                cur += c
        packed.append(cur)
        if len(packed) <= (2 if size == 24 else 3) and all(d.textlength(p, font=f) <= max_width for p in packed):
            return size, packed
        lines = wrap(d, text, f, max_width, 99)
        if len(lines) <= 2:
            return size, lines
    return 20, wrap(d, text, font(20, "Bold"), max_width, 99)


def rain_title(regs, summary):
    """雨量圖標題區（圖色估計）：主要降雨區＋最大累積毫米；毫米低但竹苗整天機率高時加一句。
    回 [(文字, 顏色)]；沒有估計值回 []。"""
    where = re.search(r"主要降雨區：([^）]+)", summary or "")
    mm = re.search(r"最大約 ([0-9.]+)mm", summary or "")
    if not where:
        return []
    out = [(f"主要降雨區：{where.group(1)}" + (f"・最大約{mm.group(1)}mm" if mm else ""), "#1747A6")]
    home = next((r for r in regs if r["name"] == "竹、苗"), None)
    if mm and float(mm.group(1)) < LIGHT_MM and home and all((p or 0) >= LONG_POP for p in home["pops"]):
        out.append(("雨量不大、但下得久（竹苗）", "#B23B2E"))
    return out


def peak_label(h, base):
    """「最高」標籤位置（修正包3）：機率接近 100% 時長條頂端逼近上方
    天氣圖示，標籤再放長條上方會壓到雨線圖示；改放進長條內側頂端、
    白字。回 (y, 顏色)。"""
    if h >= 72:                      # 約 85% 以上：長條內側
        return base - h + 18, "#FFFFFF"
    return base - h - 46, RED


def judgement_lines(d, sentences, max_lines=JUDGE_MAX):
    """最多 max_lines 行、一行一句（依重要順序）。放不下先去掉句尾的次要依據（最後一個「、」段），
    只剩一段依據還放不下就整句捨去；不縮字、不截字。"""
    f = font(JUDGE_PT, "Bold")
    out = []
    for s in sentences:
        line = "・" + s
        while d.textlength(line, font=f) > SW - 32 and "、" in line:
            line = line.rsplit("、", 1)[0]
        if d.textlength(line, font=f) <= SW - 32:
            out.append(line)
        if len(out) == max_lines:
            break
    return out


def draw_judgement(img, d, sentences):
    """示意圖底部的規則判讀面板。"""
    from PIL import Image
    f = font(JUDGE_PT, "Bold")      # 24pt Bold：與分布圖柱上數字同級（手機縮圖可讀）
    lines = judgement_lines(d, sentences)
    if not lines:
        return
    h = 28 + JUDGE_LINE * len(lines) + 6
    y0 = 84 + scene.H - h
    layer = Image.new("RGB", (SW, h), "#FFFFFF")
    img.paste(layer, (0, y0), Image.new("L", (SW, h), 225))
    d.text((16, y0 + 15), "規則判讀，非人工（依竹東預報、昨日預報與測站）", font=font(19, "Bold"), fill="#B23B2E", anchor="lm")
    for i, ln in enumerate(lines):
        d.text((16, y0 + 28 + JUDGE_LINE // 2 + JUDGE_LINE * i), ln, font=f, fill="#222831", anchor="lm")


def render(path, now, regs, note, surface=None, rainmap=None, rain_summary=None, headline=None, judgement=None, sketch=None, duration=None, home=None, radiative=None):
    from PIL import Image, ImageDraw
    # P1-4：圖高 1300+UP → 1360+UP，多留一格給 24pt 兩行頁腳。
    line = headline              # 雨量摘要不進結論行，rain_summary 只用來標主要降雨區
    head_size, head_lines = fit_headline(ImageDraw.Draw(Image.new("RGB", (1080, 10))), line) if line else (25, [])
    for extra_line in (home, radiative, duration):   # 竹東體感、輻射冷卻、低溫持續各另起一行，字級跟結論行；太長就縮，不切字
        if not extra_line:
            continue
        probe = ImageDraw.Draw(Image.new("RGB", (1080, 10)))
        while head_size > 20 and probe.textlength(extra_line, font=font(head_size, "Bold")) > 1000:
            head_size -= 1
        head_lines = head_lines + wrap(probe, extra_line, font(head_size, "Bold"), 1000, 2)
    shift = 30 * max(0, len(head_lines) - 1)   # 折兩行就把下方六區整體下移，不壓區名
    img = Image.new("RGB", (1080, 1360 + UP + shift), PANEL)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, 1080, 84], fill=HEAD)
    d.text((540, 42), f"{now:%Y-%m-%d}({'一二三四五六日'[now.weekday()]}) 天氣早報", font=font(42, "Bold"), fill="#FFFFFF", anchor="mm")
    d.rectangle([0, 84, SW, 694 + UP], fill="#D5D9DC")
    d.rectangle([SW + 2, 84, 1080, 694 + UP], fill="#FFFFFF")
    # 左側：本站自繪天氣示意（surface 參數保留相容，不再貼氣象署地面圖原圖）
    try:
        scene.draw(img, (0, 84), sketch or scene.facts(regs, [], None, "", now), font)
    except Exception as e:                  # 示意圖出錯不能讓整張早報失敗
        print("天氣示意略過", type(e).__name__)
    if judgement:
        try:
            draw_judgement(img, d, judgement)
        except Exception as e:              # 判讀面板出錯不能讓整張早報失敗
            print("判讀面板略過", type(e).__name__)
    pill(d, 14, 98, "天氣示意")
    title = rain_title(regs, rain_summary) if rainmap else []
    top = 168 + 32 * len(title)          # 標題區佔幾行，雨量圖就往下讓幾行，不蓋到圖資
    box = (SW + 4, top, 1076, 690 + UP)
    if rainmap:
        fit(img, rainmap, box, RAIN_RATIO, RAIN_CROP, None, clean_rain)
    else:
        d.text(((box[0] + box[2]) // 2, (box[1] + box[3]) // 2), "暫無圖資", font=font(30), fill=GRAY, anchor="mm")
    pill(d, SW + 24, 98, "今日累積雨量")
    if rainmap:
        for i, (line, color) in enumerate(title):
            size = 24
            while size > 20 and d.textlength(line, font=font(size, "Bold")) > 1080 - SW - 20:
                size -= 1
            d.text((SW + 12, 180 + 32 * i), line, font=font(size, "Bold"), fill=color, anchor="lm")
        if abs(_ratio(rainmap) - RAIN_RATIO) < 0.06:
            # P1-2：五級圖例（微／少／中／多／強＋mm 範圍），畫在原圖右側已蓋白的空白處；
            # 不改原圖填色。舊的 16 色細色階 legend() 保留作函式備用，不再畫上圖。
            rain_levels_legend(d, SW + 14, top + 8)   # 左上角：台灣西側是空白，不壓到東岸與南端
    # 結論行：全寬置中畫在雙圖下方、六區名稱上方；26pt 會碰到 52pt 的區名，用 25pt 以下、y=712+UP。
    for i, hl in enumerate(head_lines):
        d.text((540, 712 + UP + i * 30 - (15 if len(head_lines) == 2 and not (duration or home or radiative) else 0)), hl,
               font=font(head_size, "Bold"), fill="#1747A6", anchor="mm")
    w = 1080 / len(regs)
    d.text((1064, 946 + UP + shift), "溫度＝今天 6 時後・降雨機率＝區內最高", font=font(20), fill=GRAY, anchor="rm")
    for i, r in enumerate(regs):
        x = int(w * i + w / 2)
        d.text((x, 762 + UP + shift), r["name"], font=font(52), fill=INK2, anchor="mm")
        icon(img, x, 866 + UP + shift, kind(r))
        base = 1080 + UP + shift
        # P1-4：0–100% 刻度底線——50% 與 100% 高度畫淺色橫線；
        # 百分比數字只標在第一區左側（共用刻度），避免六區都標而互相重疊。
        for frac in (0.5, 1.0):
            yy = base - int(100 * frac * 0.85)
            d.line([x - GROUP_HALF, yy, x + GROUP_HALF, yy], fill="#D9E1EF", width=2)
        if i == 0:
            # 50%/100% 標在第一區左側（共用刻度）；0% 就是底線本身，不另標（會撞到長條）。
            for frac, tag in ((0.5, "50%"), (1.0, "100%")):
                d.text((x + GROUP_HALF + 4, base - int(100 * frac * 0.85) - 4), tag, font=font(15), fill=GRAY, anchor="lb")   # 放在第一區與第二區之間的空隙，不與柱上數字相碰
        pops = [p for p in r["pops"] if p is not None]
        peak = max(pops) if pops else None
        for j, (p, tag) in enumerate(zip(r["pops"], "早中晚")):
            bx = x - BAR_STEP + j * BAR_STEP     # 早中晚三條緊靠成一組（間隙 4px），組與組之間留白
            h = 0 if p is None else int(p * 0.85)
            # P1-4：最高的那格用深藍＋「最高」小標；其餘維持原色。
            is_peak = p is not None and peak is not None and p == peak and len(set(pops)) > 1   # 三格一樣就不標「最高」
            if h:
                d.rectangle([bx - BAR_HALF, base - h, bx + BAR_HALF, base], fill="#1747A6" if is_peak else BAR)
            # P1-4：數字 22pt 灰色 → 26pt 深色。
            d.text((bx, base - h - 16), "–" if p is None else f"{p}", font=font(24, "Bold"), fill=INK2, anchor="mm")
            if is_peak and h:
                ly, lfill = peak_label(h, base)
                d.text((bx, ly), "最高", font=font(20, "Bold"), fill=lfill, anchor="mm")
            d.ellipse([bx - 20, base + 10, bx + 20, base + 50], fill=RED)   # 直徑 40 < 間距 46，不相碰
            d.text((bx, base + 29), tag, font=font(25, "Bold"), fill="#FFFFFF", anchor="mm")
        d.line([x - GROUP_HALF, base + 2, x + GROUP_HALF, base + 2], fill="#A9AFB3", width=3)
        d.text((x, 1164 + UP + shift), phrase(r), font=font(40), fill=INK2, anchor="mm")
        temp = "–" if r["lo"] is None else f"{r['lo']}-{r['hi']}°"
        d.text((x, 1218 + UP + shift), temp, font=font(42), fill=INK2, anchor="mm")
        missing = r.get("total", 0) - r.get("count", r.get("total", 0))
        if missing:
            d.text((x, 797 + UP + shift), f"缺 {missing} 縣市", font=font(18), fill=RED, anchor="mm")
    d.line([20, 1252 + UP + shift, 1060, 1252 + UP + shift], fill="#B9BEC2", width=2)
    # P1-4：頁腳 20pt → 24pt，超過一行就折成兩行（寬 1040px、最多 3 行）。
    footer = f"長條為各時段降雨機率（%，非雨量），取區內縣市最高・溫度為今天 6 時後、區內最低到最高・資料：中央氣象署・{note}"
    if home and "體感" in home:
        footer += "。體感：Open-Meteo（DWD ICON）模式估算，CC BY 4.0"
    top = 1276 + UP + shift
    for line in wrap(d, footer, font(24), 1040, 3):
        d.text((540, top), line, font=font(24), fill=GRAY, anchor="mm")
        top += 30
    img.save(path, "JPEG", quality=88, optimize=True)   # LINE 預覽圖上限 1 MB


def load(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def dump(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)


def baseline(state, now, regs, next_regs=None):
    """轉涼提示比較用的今天各區高低溫。明天的值取自同一次抓取（任務 20261230-01）。中午後重建早報不覆蓋早上的值；早上沒產過就留空（轉涼提示略過），不拿殘缺時段充數。"""
    today = now.date().isoformat()
    if now.time() < BASELINE_END:
        out = {"regs": [{"name": r["name"], "lo": r["lo"], "hi": r["hi"]} for r in regs], "regs_date": today}
        if next_regs:
            out.update(next_regs=next_regs, regs_made=now.isoformat(timespec="seconds"))
        return out
    if state and state.get("regs_date") == today:
        return {k: state[k] for k in ("regs", "regs_date", "next_regs", "regs_made") if k in state}
    return {"regs": [], "regs_date": None}


def previous_temps(state, now):
    """昨天早報存的竹苗 [低, 高]；同一天重做沿用第一次記下的值；沒有就 None，不猜。"""
    today = now.date().isoformat()
    if not state:
        return None
    if state.get("date") == today:
        return state.get("prev_temps")
    if state.get("regs_date") != (now.date() - timedelta(days=1)).isoformat():
        return None
    return next(([r.get("lo"), r.get("hi")] for r in state.get("regs") or [] if r.get("name") == "竹、苗"), None)


def taipei_lows_from(fc):
    """forecast.json 的台北（中正區）預報 → {日期: 低溫}。本輪沒抓到／沿用舊資料／格式不對都回 {}，不猜等級。"""
    try:
        sec = (fc or {}).get("taipei") or {}
        if sec.get("ok") and not sec.get("stale") and sec.get("data"):
            return insights.taipei_lows(sec["data"])
    except Exception as e:
        print("台北預報略過", type(e).__name__)
    return {}


def due(now):
    return START <= now.time() < END


def made_today(state, now, statedir):
    return bool(state) and state.get("layout") == LAYOUT and state.get("date") == now.date().isoformat() and os.path.exists(os.path.join(statedir, "img.jpg"))


def scheduled(state):
    """這張是 05:40 之後由排程做的（或已在時段內傳出）。"""
    return datetime.fromisoformat(state["made"]).time() >= START and (state.get("mode") == "auto" or state.get("sent", False))


def need(state, now, mode, statedir):
    """要不要重新產圖。時段內只認 05:40 之後做的圖。"""
    if mode in ("preview", "send"):
        return not (made_today(state, now, statedir) and state.get("sent") and mode == "preview")
    if not due(now):
        return False
    return not (made_today(state, now, statedir) and scheduled(state))


def distribution_periods(data, day):
    """四時段（清晨/中午/傍晚/深夜）六區溫度與天氣，供 insights.render_distribution。"""
    out = []
    for label, hour in (("清晨", 6), ("中午", 12), ("傍晚", 18), ("深夜", 21)):
        rows = []
        for name, counties_ in REGIONS:
            temps, wxs = [], []
            for c in counties_:
                el = data.get(c, {})
                for r in el.get("溫度", []):
                    if (r.get("t") or "").startswith(day) and int(r["t"][11:13]) == hour and r.get("Temperature") is not None:
                        temps.append(float(r["Temperature"]))
                for r in el.get("天氣現象", []):
                    if (r.get("t") or "").startswith(day) and int(r["t"][11:13]) <= hour and r.get("Weather"):
                        wxs.append(r["Weather"])
            lo, hi = span(temps, temps)
            rows.append({"name": name, "temp": lo, "hi": hi, "wx": wxs[-1] if wxs else ""})
        out.append((label, rows))
    return out


def outlook_region_days(data, now):
    """六區未來七日展望。縣市預報只涵蓋約四日，涵蓋外的日子
    lo/hi/pop 全 None 明標無資料，不跳過、不編造（修正包3）。"""
    out = []
    for name, counties_ in REGIONS:
        days = []
        for i in range(7):
            day = (now + timedelta(days=i)).date().isoformat()
            sums = [county_summary(data[c], day) for c in counties_ if c in data]
            lo, hi = span([g[0] for g in sums], [g[1] for g in sums])
            pops = [p for g in sums for p in g[2] if p is not None]
            days.append({"date": day, "lo": lo, "hi": hi,
                         "pop": max(pops) if pops else None})
        out.append((name, days))
    return out

def counties(records):
    out = {}
    for group in records.get("Locations", []):
        for loc in group.get("Location", []):
            name = (loc.get("LocationName") or "").replace("台", "臺")
            el = {}
            for e in loc.get("WeatherElement", []):
                rows = []
                for t in e.get("Time", []):
                    row = {"t": t.get("DataTime") or t.get("StartTime"), "end": t.get("EndTime")}
                    for ev in t.get("ElementValue", []):
                        for k, v in ev.items():
                            row[k] = None if v in ("", " ", "-", "-99", None) else v
                    rows.append(row)
                el[e.get("ElementName")] = rows
            out[name] = el
    return out


def surface_chart(key, path, get=fetch.download):
    """氣象署地面天氣圖。成功回 (圖檔路徑, 發布時間 datetime 或 None)；失敗回 None（早報照做）。
    舊寫法只回路徑，build() 會用 _surface_result() 同時相容路徑字串、(路徑, 時間) 與 None。"""
    try:
        q = urllib.parse.urlencode({"Authorization": key, "downloadType": "WEB", "format": "JSON"})
        meta = get(fetch.FILEAPI + "F-C0035-001?" + q).decode("utf-8-sig", "replace")
        url = re.search(r'(?:ProductURL|uri)["\']?\s*[>:]\s*["\']?(https?:[^"\'<\s]+)', meta, re.I).group(1)
        body = get(url.replace("\\/", "/"))
        if not any(body.startswith(m) for m, _ in fetch.IMAGE_TYPES):
            raise ValueError("不是圖片")
        with open(path, "wb") as f:
            f.write(body)
        t = re.search(r'(?:IssueTime|DateTime|StartTime|sent)["\']?\s*[>:]\s*["\']?(\d{4}-\d\d-\d\d[T ]\d\d:\d\d(?::\d\d)?(?:\+\d\d:\d\d)?)', meta, re.I)
        issued = None
        if t:
            try:
                issued = datetime.fromisoformat(t.group(1).replace(" ", "T"))
            except ValueError:
                issued = None
        return path, issued
    except Exception as e:
        print("地面天氣圖失敗", type(e).__name__)
        return None


def _surface_result(result):
    """把 surface_chart 的回傳值正規化為 (路徑或 None, 發布時間或 None)。"""
    if result is None:
        return None, None
    if isinstance(result, (tuple, list)):
        return result[0], (result[1] if len(result) > 1 else None)
    return result, None


def rain_map(outdir, now):
    """回傳 (圖檔路徑或 None, 圖資時間或 None, 是否為今天清晨後的版本)。"""
    maps = ((load(os.path.join(outdir, "typhoon.json"), {}) or {}).get("maps") or {}).get("data") or []
    # 必須精確取 "0–12 小時"：舊寫法 startswith("0") 在 6h 圖加入後會誤取 "0–6 小時"。
    m = next((x for x in maps if x.get("label") in ("0–12 小時", "0-12 小時")), None)
    if not m:
        return None, None, False
    issued = datetime.fromisoformat(m["issued"]) if m.get("issued") else None
    fresh = bool(issued) and issued.date() == now.date() and issued.hour >= 4
    if issued and (now.date() - issued.date()).days > 0:
        return None, issued, False                      # 昨天以前的圖不放
    return os.path.join(outdir, m["file"]), issued, fresh


# 縣市一週預報抓不到時的備援：鄉鎮預報檔裡各縣市的代表鄉鎮
SEATS = {"臺北市": "中正區", "新北市": "板橋區", "桃園市": "桃園區", "新竹市": "東區", "新竹縣": "竹北市", "苗栗縣": "苗栗市",
         "臺中市": "西屯區", "彰化縣": "彰化市", "南投縣": "南投市", "雲林縣": "斗六市", "嘉義市": "西區", "嘉義縣": "太保市",
         "澎湖縣": "馬公市", "臺南市": "中西區", "高雄市": "苓雅區", "屏東縣": "屏東市", "基隆市": "仁愛區", "宜蘭縣": "宜蘭市",
         "花蓮縣": "花蓮市", "臺東縣": "臺東市", "金門縣": "金城鎮", "連江縣": "南竿鄉"}


def seat_weekly(outdir, now):
    """{縣市: 代表鄉鎮一週要素}；超過 12 小時的舊檔不用。"""
    towns, out = os.path.join(outdir, "towns"), {}
    for c in load(os.path.join(towns, "index.json"), []) or []:
        d = load(os.path.join(towns, c.get("file") or ""), {}) or {}
        name = (c.get("county") or "").replace("台", "臺")
        town = (d.get("towns") or {}).get(SEATS.get(name))
        if town and d.get("fetched") and now - datetime.fromisoformat(d["fetched"]) <= timedelta(hours=12):
            out[name] = town["weekly"]
    return out


def relabel(outdir, statedir, now):
    """網站 headline 跟早報竹苗格用同一個三級詞（任務 20270102-02）。forecast.json 在抓取時算的
    headline 沒有夜雨判定，這裡用今天清晨早報記下的竹苗格（沒有就用夜雨紀錄）重寫；只改 headline。"""
    path = os.path.join(outdir, "forecast.json")
    fc = load(path, {}) or {}
    ins = fc.get("insights") or {}
    weekly = fc.get("weekly") or {}
    if not ins.get("ok") or not (ins.get("data") or {}).get("headline") or not weekly.get("ok"):
        return
    state = load(os.path.join(statedir, "state.json")) or {}
    snap = state.get("morning_snap") or {}
    cells = snap.get("regs") or [] if snap.get("date") == now.date().isoformat() else []
    cell = next((r for r in cells if r["name"] == "竹、苗" and r.get("hi") is not None), None)
    if cell:
        night = cell.get("night_rain")
    else:
        obs_rain = ((load(os.path.join(outdir, "obs.json"), {}) or {}).get("rain") or {})
        night = night_record(obs_rain, state, now).get("竹、苗", [None])[0]
    new = fetch.town_insights(weekly.get("data"), (fc.get("hourly") or {}).get("data"),
                              fetch._fresh_data(fc.get("taipei")),
                              word=phrase(cell) if cell else None, night_rain=night)
    if new.get("headline"):
        ins["data"]["headline"] = new["headline"]
        dump(path, fc)


def build(outdir, statedir, now, mode, key, get_records=None, chart=surface_chart, draw=render, get_week=None):
    state_path = os.path.join(statedir, "state.json")
    state = load(state_path)
    if not need(state, now, mode, statedir):
        return False
    rain_path, issued, fresh = rain_map(outdir, now)
    if mode == "auto" and not fresh and now.time() < FALLBACK:
        print("早報：雨量圖尚未更新，下一輪再試")
        return False
    records = (get_records or (lambda: fetch.get("F-D0047-089", key)))()
    data = counties(records)
    summaries = {c: county_summary(data[c], now.date().isoformat()) for _, cs in REGIONS for c in cs if c in data}
    regs = regions(summaries)
    obs_rain = ((load(os.path.join(outdir, "obs.json"), {}) or {}).get("rain") or {})
    night = night_record(obs_rain, state, now)
    felt = feel.lowest(feel.load(outdir), now.date().isoformat(), 6, now)
    for r in regs:
        if r["name"] == "竹、苗" and felt:
            r["felt"] = felt[0]
        if r["name"] in night:
            r["night_rain"] = night[r["name"]][0]
            print("早報夜雨觀測 {}：{}（區內 {}/{} 站、竹東周邊 {}/{} 站）".format(r["name"], *night[r["name"]]))
    for line in span_log(summaries):
        print("早報六區區間", line)
    lacking = [r["name"] for r in regs if r["hi"] is None]
    if lacking and len(lacking) < len(regs):
        print("早報：部分區缺資料，照出其餘各區：", "、".join(lacking))
    if len(lacking) == len(regs):
        # 只印名稱（公開資訊），方便查格式
        first = next(iter(data.values()), {})
        raise ValueError(f"縣市預報不完整：地點 {list(data)[:3]}，要素 {list(first)}")
    os.makedirs(statedir, exist_ok=True)
    # 頁腳補齊產圖與雨量圖版次時間、免責聲明。chart 參數保留相容，示意圖不需要地面天氣圖。
    note = f"產圖 {now:%m/%d %H:%M}"
    note += f"。雨量圖 {issued:%m/%d %H:%M} 版" if issued else "。雨量圖時間不明"
    note += "。僅供參考，以中央氣象署官網為準"
    overview = county_overview(data, now.date().isoformat())
    extra = {}                  # overview 只給示意圖與規則判讀用，不上圖（瓜瓜 2026-12-24 去重裁決）
    # 竹東鄉鎮一週預報（forecast.json）：結論行的高溫降幅與預警文字共用同一份日資料、同一函式
    fc_days = (((load(os.path.join(outdir, "forecast.json"), {}) or {}).get("insights") or {})
               .get("data") or {}).get("days") or []
    tp_lows = taipei_lows_from(load(os.path.join(outdir, "forecast.json"), {}))
    headline = insights.morning_headline(fc_days, now.date().isoformat(), tp_lows)
    if headline:
        extra["headline"] = headline
    home = feel.today_line(load(os.path.join(outdir, "forecast.json"), {}), feel.load(outdir), now,
                           tp_lows.get(now.date().isoformat()))
    if home:
        extra["home"] = home
        print("早報：", home)
    lasting = insights.cold_duration((load(os.path.join(outdir, "forecast.json"), {}) or {}).get("hourly"), now,
                                     day=now.date().isoformat())
    if lasting:
        extra["duration"] = lasting
    cooling = insights.radiative_cooling((load(os.path.join(outdir, "forecast.json"), {}) or {}).get("hourly"),
                                         (now.date() + timedelta(days=1)).isoformat(), now)
    if cooling:
        extra["radiative"] = cooling
        print("早報：", cooling)
    cold_wave = insights.cold_level(tp_lows.get(now.date().isoformat())) == "寒流"
    # P1-2：雨勢摘要（圖色估計，僅供參考）。雨量圖檔不存在／讀不到就沒有摘要，早報照做。
    # draw 是測試用的 mock 時可能不接受 rain_summary kwarg，所以只有估到值才傳。
    if rain_path and os.path.exists(rain_path):
        summary = rain_summary_text(rain_max_from_image(rain_path))
        if summary:
            extra["rain_summary"] = summary
    try:    # 天氣示意要畫的元素：觀測讀不到就只畫輪廓與降雨機率
        obs = ((load(os.path.join(outdir, "obs.json"), {}) or {}).get("weather") or {})
        extra["sketch"] = scene.facts(regs, obs.get("data") or [],
                                      datetime.fromisoformat(obs["fetched"]) if obs.get("fetched") else None,
                                      overview or "", now)
        extra["sketch"]["quiet_pressure"] = cold_wave
    except Exception as e:
        print("天氣示意資料略過", type(e).__name__)
    try:    # 規則判讀（測站實測＋竹東預報）：任何一步失敗就不講，早報照做
        obs = ((load(os.path.join(outdir, "obs.json"), {}) or {}).get("weather") or {})
        fcw = load(os.path.join(outdir, "forecast.json"), {}) or {}
        obs_time = datetime.fromisoformat(obs["fetched"]) if obs.get("fetched") else None
        wpops = [p for r in regs if r["name"].startswith("北") for p in r["pops"] if p is not None]   # 東北季風迎風面＝北部（北、桃）
        home = next((r for r in regs if r["name"] == "竹、苗"), None)    # 判讀句的濕冷跟竹苗格一致
        said = synoptic.judge(obs.get("data") or [], ((fcw.get("hourly") or {}).get("data")) or {}, overview or "", now, obs_time,
                              windward_pop=max(wpops) if wpops else None, cold_wave=cold_wave,
                              word=phrase(home) if home and home["hi"] is not None else None,
                              rained=bool(home and home.get("night_rain")))
        if said:
            extra["judgement"] = [x for x in said if not x.startswith("冷高壓偏強")][:JUDGE_MAX]   # Liu 2026-12-24 不要這句
    except Exception as e:
        print("規則判讀略過", type(e).__name__)
    prev = previous_temps(state, now)
    try:    # 概況判讀放最前面；寒流且測站判讀已有句子時沿用寒流判讀，不重講
        today = next(([r["lo"], r["hi"]] for r in regs if r["name"] == "竹、苗"), None)
        cell = next((r for r in regs if r["name"] == "竹、苗"), None)
        lines = overview_lines((load(os.path.join(outdir, "forecast.json"), {}) or {}).get("hourly"),
                               now.date().isoformat(), prev, today,
                               word=phrase(cell) if cell and cell["hi"] is not None else None,
                               felt=felt[0] if felt else None, rained=bool(cell and cell.get("night_rain")))
        if lines and not (cold_wave and extra.get("judgement")):
            print("早報概況判讀", lines)
            extra["judgement"] = (lines + extra.get("judgement", []))[:JUDGE_MAX]
    except Exception as e:
        print("規則判讀略過", type(e).__name__)
    snap = morning_snapshot(state, now)
    if snap:                    # 上面用午後資料算出的這幾項整批換回早上版
        regs = snap["regs"]
        for k in SNAP_KEYS:
            extra.pop(k, None)
        extra.update(snap["extra"])
        made = datetime.fromisoformat(snap["made"])
        note += f"。清晨數值沿用 {made:%H:%M}"
        print(f"早報：{END:%H:%M} 後重建，沿用 {made:%H:%M} 早上的分區、體感、低溫持續與判讀")
    elif now.time() >= END:     # 沒有早上紀錄就照現有資料降級，圖上寫明
        note += "。無清晨紀錄，早上時段可能缺"
        print("早報：沒有當天清晨紀錄，照午後資料產圖（早上時段可能缺）")
    else:                       # 清晨產圖：存下來給之後重建沿用
        snap = {"date": now.date().isoformat(), "made": now.isoformat(timespec="seconds"),
                "regs": regs, "extra": {k: extra[k] for k in SNAP_KEYS if k in extra}}
    try:
        draw(os.path.join(statedir, "img.jpg"), now, regs, note, None, rain_path, **extra)
    except TypeError:
        # 測試用 mock draw 可能不接受 headline/rain_summary kwarg；拿掉再畫，早報照做。
        for k in ("headline", "rain_summary", "judgement", "sketch", "duration", "home", "radiative"):
            extra.pop(k, None)
        draw(os.path.join(statedir, "img.jpg"), now, regs, note, None, rain_path, **extra)
    # 05:40 之前手動傳過的，不能擋掉當天排程
    same_day = bool(state) and state.get("date") == now.date().isoformat() and datetime.fromisoformat(state["made"]).time() >= START
    # 分布圖/週展望圖：產不出來就沒有，不擋早報與部署。
    stamp = f"{now:%m/%d %H:%M} 產圖"
    periods = distribution_periods(data, now.date().isoformat())
    if now.time() < END:        # snap 就是這輪清晨紀錄，分布圖清晨列一起存
        snap["dawn"] = periods[0][1]
    elif snap and snap.get("dawn"):
        periods[0] = (f"清晨（沿用 {datetime.fromisoformat(snap['made']):%H:%M}）", snap["dawn"])
    else:
        periods[0] = ("清晨（無清晨紀錄，可能缺）", periods[0][1])
    has_dist = insights.render_distribution(os.path.join(statedir, "distribution.jpg"), periods, stamp)
    region_days = outlook_region_days(data, now)
    # 竹東鄉鎮一週預報涵蓋七日（forecast.json insights.days），放展望圖第一列，
    # 六區縣市資料涵蓋外的日子明標無資料——12/19-20 這類事件才看得到。
    if fc_days:
        region_days = [("竹東", fc_days[:7])] + region_days
    home_days = dict(region_days).get("竹東") or dict(region_days).get("竹、苗", [])
    triggered, reasons = insights.outlook_trigger(home_days)
    has_outlook = insights.render_outlook(os.path.join(statedir, "outlook.jpg"), region_days, stamp,
                                          reasons if triggered else None)
    fc = load(os.path.join(outdir, "forecast.json"), {}) or {}
    ins_data = (fc.get("insights") or {}).get("data") or {}
    warning = ins_data.get("warning")
    warning_items = ins_data.get("warning_items") or []
    # 修正包6：鄉鎮一週降雨機率缺值日（如 12/20 pop=None）回退縣市（竹苗）
    # 降雨機率重算預警，12/20 這類日子也要提降雨；重算失敗沿用原預警。
    try:
        county_pops = {d["date"]: d["pop"] for d in dict(region_days).get("竹、苗", [])
                       if d.get("pop") is not None}
        if fc_days and county_pops:
            w2 = insights.early_warning(fc_days, county_pops=county_pops, taipei=tp_lows)
            if w2:
                warning, warning_items = w2["text"], w2["items"]
    except Exception:
        pass
    # 達提前預警門檻才產低溫特報表，平常不產、不推；出不了圖時預警文字照推。
    warn_charts = []
    if warning_items:
        dst = os.path.join(statedir, "warn-cold.jpg")
        sources = (("縣市預報", lambda: counties((get_week or (lambda: fetch.get("F-D0047-091", key)))())),
                   ("各縣市代表鄉鎮", lambda: seat_weekly(outdir, now)))
        for source, load_week in sources:
            try:
                if warning_charts.render_cold(dst, load_week(), fc_days, now.date(),
                                              stamp if source == "縣市預報" else f"{stamp}（取{source}）"):
                    warn_charts.append("warn-cold")
                    print("低溫特報表資料：", source)
                    break
            except Exception as e:
                print("低溫特報表資料讀不到：", source, type(e).__name__)
    dump(state_path, {"date": now.date().isoformat(), "made": now.isoformat(timespec="seconds"), "mode": mode, "layout": LAYOUT,
                      "warn_charts": warn_charts, "prev_temps": prev,
                      "night_rain": {"date": now.date().isoformat(), "regions": night} if night else None,
                      "morning_snap": snap,
                      "headline": extra.get("headline"), "home": extra.get("home"), "radiative": extra.get("radiative"), "judgement": extra.get("judgement"), "distribution": has_dist, "outlook": has_outlook,
                      "outlook_triggered": triggered, "warning": warning,
                      "warning_items": warning_items,
                      "warning_sent_items": (state or {}).get("warning_sent_items") or [],
                      "warning_sent_marks": (state or {}).get("warning_sent_marks") or {},
                      "warning_sent": (state or {}).get("warning_sent"),
                      "warn_image_pending": (state or {}).get("warn_image_pending") if same_day else None,
                      "sent": same_day and state.get("sent", False),
                      **baseline(state, now, regs, regions(
                          {c: county_summary(data[c], (now.date() + timedelta(days=1)).isoformat())
                           for _, cs in REGIONS for c in cs if c in data}))})
    print("早報已產生", [(r["name"], r["lo"], r["hi"], r["pops"], r["count"], r["total"]) for r in regs])
    return True


def make_preview(src, dst, size=(720, 960)):
    """P1-4：LINE 預覽圖另存指定尺寸（預設 720x960）。讀不到／Pillow 缺失就回 False，不報錯。"""
    try:
        from PIL import Image
        with Image.open(src) as m:
            m.convert("RGB").resize(size, Image.LANCZOS).save(dst, "JPEG", quality=85, optimize=True)
        return True
    except Exception:
        return False


def publish(outdir, statedir, now):
    """每次部署都把今天的早報放進網站。"""
    state = load(os.path.join(statedir, "state.json"))
    if not made_today(state, now, statedir):
        return None
    name = f"morning-{now:%Y%m%d}-{datetime.fromisoformat(state['made']):%H%M}.jpg"
    preview_name = name.replace(".jpg", "-preview.jpg")
    os.makedirs(outdir, exist_ok=True)
    # 保留最近 7 張，LINE 聊天室裡的舊圖連結才不會馬上失效
    hist = os.path.join(statedir, "hist")
    os.makedirs(hist, exist_ok=True)
    shutil.copyfile(os.path.join(statedir, "img.jpg"), os.path.join(hist, name))
    # P1-4：LINE 預覽圖 720x960，另存 -preview.jpg；產不出來（例如測試用假圖）就沒有預覽圖，不擋發布。
    has_preview = make_preview(os.path.join(hist, name), os.path.join(hist, preview_name))
    mains = sorted(f for f in os.listdir(hist) if f.startswith("morning-") and not f.endswith("-preview.jpg"))
    for old in mains[:-7]:
        os.remove(os.path.join(hist, old))
        old_prev = os.path.join(hist, old.replace(".jpg", "-preview.jpg"))
        if os.path.exists(old_prev):
            os.remove(old_prev)
        old_out = os.path.join(outdir, old.replace(".jpg", "-preview.jpg"))
        if os.path.exists(old_out):
            os.remove(old_out)
    for f in sorted(os.listdir(hist)):
        if f.startswith("morning-"):
            shutil.copyfile(os.path.join(hist, f), os.path.join(outdir, f))
    extra_files = {}
    made = state.get("warn_charts") or []
    for key in ("distribution", "outlook", "warn-cold"):
        src = os.path.join(statedir, key + ".jpg")
        wanted = key in made if key.startswith("warn-") else state.get(key)
        if wanted and os.path.exists(src):
            fname = f"{key}-{now:%Y%m%d}.jpg"
            shutil.copyfile(src, os.path.join(outdir, fname))
            extra_files[key] = fname
    dump(os.path.join(outdir, "morning.json"),
         {"date": state["date"], "file": name, "made": state["made"],
          "preview": preview_name if has_preview else None,
          "headline": state.get("headline"), **extra_files})
    return name


def push_image(token, user, url, retry_key, preview_url=None, opener=urllib.request.urlopen):
    """P1-4：previewImageUrl 改用 720x960 預覽圖（有才用，沒有就沿用原圖）。"""
    req = urllib.request.Request(
        notify.PUSH_URL, method="POST",
        data=json.dumps({"to": user, "messages": [{"type": "image", "originalContentUrl": url, "previewImageUrl": preview_url or url}]}).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}", "X-Line-Retry-Key": retry_key})
    try:
        with opener(req, timeout=30) as r:
            return r.status == 200
    except urllib.error.HTTPError as e:
        if e.code == 409:
            return True
        print(f"早報推播失敗 HTTP {e.code}")
    except Exception as e:
        print(f"早報推播失敗 {type(e).__name__}")
    return False


def push(statedir, now, mode, env, sender=push_image):
    state_path = os.path.join(statedir, "state.json")
    state = load(state_path)
    if mode == "preview" or not made_today(state, now, statedir):
        return False
    pending = state.get("warn_image_pending")
    if mode == "auto" and pending and state.get("sent"):
        token, user = env.get("LINE_TOKEN", "").strip(), env.get("LINE_USER_ID", "").strip()
        left = [p for p in pending if not push_image(token, user, *p)]
        if left != pending:
            state = {**state, "warn_image_pending": left or None}
            dump(state_path, state)
    if mode == "auto" and (state.get("sent") or not due(now) or not scheduled(state)):
        return False
    token, user, site = (env.get(k, "").strip() for k in ("LINE_TOKEN", "LINE_USER_ID", "SITE_URL"))
    if not (token and user and site):
        print("早報：缺少 LINE 設定，未傳送")
        return False
    url = f"{site.rstrip('/')}/data/morning-{now:%Y%m%d}-{datetime.fromisoformat(state['made']):%H%M}.jpg"
    preview_url = url.replace(".jpg", "-preview.jpg")
    # 排程：同一天固定的 retry key，避免重複傳；手動傳送每次都是新的
    key = str(uuid.uuid5(uuid.NAMESPACE_URL, "morning/" + state["date"])) if mode == "auto" else str(uuid.uuid4())
    try:
        sent = sender(token, user, url, key, preview_url)
    except TypeError:
        # 相容舊版 sender（只接受 4 個位置參數，例如 cooldown.py 傳入的舊簽名）
        sent = sender(token, user, url, key)
    if not sent:
        return False
    # 提前預警文字（修正包5 多筆並列）：逐筆去重，只推還沒推過的筆，
    # 新增一筆不會把舊筆重推一次。無 items 的舊 state 沿用整則去重。
    # 去重鍵（12/29 09:11 裁決第 4 點）：目標日期×種類×嚴重程度，與文案無關；
    # 舊版全文紀錄先讀成同一種鍵，所以文案改了也不重推，升級或新日期才推。
    # 失敗不影響早報已送出狀態。
    items = state.get("warning_items") or []
    if items:
        sent_items = state.get("warning_sent_items") or []
        sent_marks = insights.warn_sent_marks(state, now.date())
        fresh = []
        for it in items:
            date, marks = insights.warn_item_marks(it, now.date())
            if not marks:
                # 讀不出種類（不該發生）：退回全文比對，寧可照舊不漏也不亂擋
                if it.get("text") not in sent_items:
                    fresh.append((it, date, marks))
            elif insights.warn_is_fresh(date, marks, sent_marks):
                fresh.append((it, date, marks))
        for it, date, marks in fresh:
            print(f"提前預警去重：{date} {marks} 要推（新種類、新日期或升級）")
        if items and not fresh:
            print(f"提前預警去重：{len(items)} 筆都推過，不重推")
        fresh_items = [it for it, _, _ in fresh]
        if fresh:
            warn = ("天氣提前預警：\n" + "\n".join("・" + it["text"] for it in fresh_items)
                    + "\n資料：中央氣象署一週預報。")
            if env.get("SITE_URL", "").strip():
                warn += "\n降雨預報：" + env["SITE_URL"].strip().rstrip("/") + "/#rain"
            try:
                if notify.send(env, warn, str(uuid.uuid5(uuid.NAMESPACE_URL, "warn/" + warn))):
                    for _, date, marks in fresh:
                        if date and marks:
                            sent_marks = insights.warn_merge(sent_marks, date, marks)
                    state = {**state, "warning_sent_items":
                             sent_items + [it["text"] for it in fresh_items],
                             "warning_sent_marks": sent_marks}
                    # 預警圖跟著新預警筆一起推，去重同 warning_sent_items
                    site = env.get("SITE_URL", "").strip().rstrip("/")
                    failed = []
                    for kind in state.get("warn_charts") or []:
                        img_url = f"{site}/data/{kind}-{now:%Y%m%d}.jpg"
                        retry = str(uuid.uuid5(uuid.NAMESPACE_URL, kind + "/" + warn))
                        if not push_image(token, user, img_url, retry):
                            failed.append([img_url, retry])
                    if failed:
                        state = {**state, "warn_image_pending": failed}
            except Exception:
                pass
    else:
        warn = state.get("warning")
        if warn and state.get("warning_sent") != warn:
            try:
                if notify.send(env, warn, str(uuid.uuid5(uuid.NAMESPACE_URL, "warn/" + warn))):
                    state = {**state, "warning_sent": warn}
            except Exception:
                pass
    dump(state_path, {**state, "sent": True})
    print("早報已推播")
    return True


def main(argv, env=os.environ):
    now = datetime.now(fetch.TPE)
    mode = env.get("MORNING_MODE") or "auto"
    cmd = argv[0]
    if cmd == "need":
        state = load(os.path.join(argv[2], "state.json"))
        print(f"need={'true' if need(state, now, mode, argv[2]) else 'false'}")
    elif cmd == "build":
        try:
            build(argv[1], argv[2], now, mode, env.get("CWA_API_KEY", "").strip())
        except Exception as e:
            msg = str(e) if isinstance(e, (RuntimeError, ValueError)) else type(e).__name__
            print("早報產生失敗", msg)
        publish(argv[1], argv[2], now)
        try:
            relabel(argv[1], argv[2], now)
        except Exception as e:      # headline 維持抓取時的版本，不擋部署
            print("網站結論行沿用原版", type(e).__name__)
    elif cmd == "push":
        push(argv[1], now, mode, env)


if __name__ == "__main__":
    main(sys.argv[1:])
