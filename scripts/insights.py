#!/usr/bin/env python3
"""規則式判讀摘要、溫度/天氣分布圖、週展望與提前預警（改進包）。

全部用既有氣象署鄉鎮/縣市預報資料推導，措辭與版式皆本站原創，
不複製任何付費服務的文字、版式、logo 或配色。
純函式優先；畫圖失敗一律回 False，不擋部署。
"""
from datetime import datetime, timedelta

# 本站淺色總帳風（與早報/前端一致）
BG, CARD, INK, SUB, LINE, BLUE, TEAL = "#F2F5FB", "#FFFFFF", "#142038", "#55627D", "#D9E1EF", "#1747A6", "#0891B2"
RED, GREEN = "#C62828", "#157347"


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


# 體感代理條件（任務 20270101-01）：只在雨量觀測拿不到時用；20270102-02 起只成立「寒冷」，不成立濕冷。
PROXY_FELT, PROXY_RH, PROXY_HI = 10, 70, 16


def proxy_damp_cold(r):
    """觀測缺（r 沒有 night_rain）時：體感 ≤10°（Open-Meteo 模式估算）、陰佔一半以上、濕度 ≥70%、高溫 ≤16° 四項齊備。"""
    hi, rh, felt, wx = r.get("hi"), r.get("rh"), r.get("felt"), r.get("wx") or []
    if "night_rain" in r or None in (hi, rh, felt) or not wx:
        return False
    return felt <= PROXY_FELT and rh >= PROXY_RH and hi <= PROXY_HI and sum("陰" in str(w) for w in wx) * 2 >= len(wx)


# 冷天（低溫端 ≤14° 或高溫 ≤18°）三級（任務 20270102-02），六區格與網站 headline 共用。
# 濕冷＝夜裡雨量站實測有雨，或最高降雨機率 ≥ WET_POP；
# 寒冷＝降雨機率 ≥ MID_POP 但未達 WET_POP、缺降雨機率、或沒有夜雨觀測而體感代理成立（乾濕不下定論）；
# 乾冷＝其餘。濕度與天氣現象的「雨」字都不單獨成立濕冷。
LEVELS = ("濕冷", "寒冷", "乾冷")
WET_POP, MID_POP = 60, 40


def cold_word(pop):
    """冷天只看降雨機率時的三級詞；pop=None 不猜乾濕。"""
    if pop is None:
        return "寒冷"
    return "濕冷" if pop >= WET_POP else "寒冷" if pop >= MID_POP else "乾冷"


def comfort_phrase(hi, lo=None, pop=None, rh=None, wx=None):
    """舒適度用詞（修正包6，Liu 2026-12-16/17 校準）：看清晨低溫+濕度+降雨，
    不被白天高溫拉走。15-17°寫稍涼（17°左右台灣算涼/冷），濕+雨寫濕涼，
    舒適要真的不冷不熱。12/17 竹苗 19-24°、濕度 88-90% 寫「舒適溫暖」被判太超過。
    """
    if hi is None:
        return "無資料"
    known, pop = pop, pop or 0
    wet = pop >= 40 or (wx and "雨" in str(wx))
    damp = rh is not None and rh >= 80
    lo = hi if lo is None else lo
    if lo <= 14 or hi <= 18:
        return cold_word(known)
    if lo <= 17:
        if pop >= 60:
            return "濕冷"
        return "濕涼" if wet else "稍涼"
    if lo <= 19 and (wet or damp):
        return "濕涼" if wet else "稍涼"
    if pop >= 60:
        return "有雨濕涼" if hi <= 26 else "有雨偏悶"
    if hi >= 29:
        return "溫暖偏熱"
    if hi >= 24 and lo >= 20 and not damp:
        return "舒適溫暖"
    return "涼爽舒適" if not damp else "稍涼"


def region_phrase(r):
    """早報六區用：r 需有 hi/lo/pops/wx，可選 rh（平均相對濕度）。"""
    pops = [p for p in r.get("pops", []) if p is not None]
    hi, lo = r.get("hi"), r.get("lo")
    if hi is not None:
        low = hi if lo is None else lo
        cold, cool = low <= 14 or hi <= 18, low <= 17
        # 任務 20270101-01：不只看降雨機率，夜裡雨量站實測有雨 → 濕
        if cold and r.get("night_rain"):
            return "濕冷"
        if cool and r.get("night_rain"):
            return "濕涼"
    word = comfort_phrase(r.get("hi"), r.get("lo"), max(pops) if pops else None,
                          r.get("rh"), " ".join(r.get("wx", [])))
    # 沒有夜雨觀測時，體感代理只能說「不確定乾」→ 中間級（任務 20270102-02：濕度不單獨成立濕冷）
    return "寒冷" if word == "乾冷" and proxy_damp_cold(r) else word


DROP_MIN = 4          # 高溫降幅達這個值才算「轉涼」；結論行與預警共用

# 冷空氣強度分級（2026-12-23 Liu 拍板）：只看氣象署「台北」預報低溫（臺北市中正區一週預報的當日最低溫），
# 竹東／竹苗低溫只寫當地溫度、不拿來定級。≤10 寒流；>10–12 強烈大陸冷氣團；>12–14 大陸冷氣團；>14 不定級。
COLD_LEVELS = ((10, "寒流"), (12, "強烈大陸冷氣團"), (14, "大陸冷氣團"))


def cold_level(taipei_low):
    """台北預報低溫 → 冷空氣等級名稱；沒有資料或 >14° 回 None（不猜等級）。邊界含等號：10.0 寒流、12.0 強烈、14.0 大陸冷氣團。"""
    lo = _num(taipei_low)
    if lo is None:
        return None
    for limit, name in COLD_LEVELS:
        if lo <= limit:
            return name
    return None


def low_date(r):
    """12 小時低溫屬於哪一天：清晨那天。依時段「結束時間」歸日（18:00→翌日 06:00 算翌日）；
    沒有結束時間、或剛好結束在 00:00，用開始日。竹東、台北、低溫特報表、網站一週預報同一口徑（任務 20261230-01）。"""
    t, end = r.get("t") or "", r.get("end") or ""
    date = end[:10] if len(end) >= 16 and end[11:16] != "00:00" else t[:10]
    return date if len(date) == 10 else None


def taipei_lows(weekly):
    """台北（中正區）一週預報（fetch.town_forecast 格式）→ {日期: 低溫}；沒有資料回 {}。
    低溫歸日見 low_date。"""
    lows = {}
    for r in (weekly or {}).get("最低溫度", []):
        date, v = low_date(r), _num(r.get("MinTemperature"))
        if date and v is not None:
            lows[date] = v if date not in lows else min(lows[date], v)
    return lows


def cold_wording(taipei_low):
    """氣象署分級（臺北日最低溫）：大陸冷氣團 >12–14、強烈 >10–12、寒流 ≤10。
    這裡用預報值，所以一律寫「預報達…」，不寫成已實測。"""
    lvl = cold_level(taipei_low)
    return None if lvl is None else f"預報達{lvl}"


def cold_clause(taipei, date):
    """「台北低溫 N°（講法）」；該日沒有台北資料或沒達 14° 回 None。"""
    lo = (taipei or {}).get(date)
    word = cold_wording(lo)
    return None if word is None else f"台北低溫 {lo:g}°（{word}）"


DUR_LIMIT = 13      # 竹東逐時氣溫「以下」門檻（°C，含 13）
DUR_MIN = 24        # 連續未滿這個時數不寫
DUR_GAP = 3         # 相鄰預報點最多差幾小時仍算連續（超過就當作資料缺口）
DUR_STALE = 12      # 沿用的舊資料超過幾小時不用


def _temp_points(rows):
    """[{t, Temperature}] → [(時間, 氣溫或 None)]；時間讀不出的列略過。"""
    from datetime import datetime
    out = []
    for r in rows or []:
        try:
            out.append((datetime.fromisoformat(r["t"]), _num(r.get("Temperature"))))
        except (KeyError, TypeError, ValueError):
            continue
    return out


def cold_history(old, sec, limit=DUR_LIMIT):
    """上一輪的 hourly 段 → 本輪預報第一點之前、仍接得上的低溫尾段（含前面一個回溫點當起點證明）。

    氣象署逐時預報只從發布時間起，低溫開始後起點會掉出資料；靠這段接回「整段」的起點。
    """
    try:
        now_pts = _temp_points(sec["data"]["溫度"])
        if not now_pts:
            return []
        first = min(t for t, _ in now_pts)
        prev = dict(_temp_points(old.get("earlier")))
        prev.update(_temp_points(old["data"]["溫度"]))
        kept, after = [], first
        from datetime import timedelta
        for t in sorted((t for t in prev if t < first), reverse=True):
            v = prev[t]
            if v is None or after - t > timedelta(hours=DUR_GAP):
                break
            kept.append({"t": t.isoformat(), "Temperature": f"{v:g}"})
            if v > limit:
                break
            after = t
        return kept[::-1]
    except (AttributeError, KeyError, TypeError, ValueError):
        return []


def cold_duration(sec, now, limit=DUR_LIMIT, min_hours=DUR_MIN, day=None):
    """forecast.json 的 hourly 段 → 低溫持續時間一句話；不成立或資料不足回 None。

    看整段（起點到最後一個 ≤limit 的預報點）是否達 min_hours，已開始的段也顯示。
    整段時數含頭尾兩個整點；「已約」是起點到現在經過的時數。到資料尾端或缺值仍未回溫、或起點早於手上資料，只能寫「至少」。
    取最早一段尚未結束且達門檻的；給 day（YYYY-MM-DD）時，優先取涵蓋那天的一段。
    """
    seg = cold_segment(sec, now, day, limit, min_hours)
    return seg[0] if seg else None


def cold_segment(sec, now, day=None, limit=DUR_LIMIT, min_hours=DUR_MIN):
    """回 (持續句, 這段是否涵蓋 day)；沒有達門檻的段回 None。判定規則同 cold_duration。
    涵蓋＝起點日 ≤ day ≤ 最後一個低溫點的日期。主標只有涵蓋時才講「低溫持續」
    （瓜瓜 2026-12-30 07:45：後天才開始的低溫不能讓人讀成明天就冷）。"""
    from datetime import datetime, timedelta
    if not isinstance(sec, dict) or not sec.get("data"):
        return None
    if sec.get("stale"):
        try:
            if now - datetime.fromisoformat(sec["fetched"]) > timedelta(hours=DUR_STALE):
                return None
        except (KeyError, TypeError, ValueError):
            return None
    elif not sec.get("ok"):
        return None
    hour = now.replace(minute=0, second=0, microsecond=0)
    merged = dict(_temp_points(sec.get("earlier")))
    merged.update(_temp_points(sec["data"].get("溫度")))
    pts = sorted(merged.items())

    def md(t):
        return f"{t.month}月{t.day}日 {t.hour} 時"   # 不用 M/D：「1/1 6 時」易看成 1/16

    first = None                               # 最早一段；沒有任何一段涵蓋 day 時用它
    start = last = None
    head_unknown = False                       # 起點就是手上第一筆：實際可能更早開始
    for i, (t, v) in enumerate(pts + [(None, None)]):   # 尾端哨兵，收掉最後一段
        joined = start is not None and t is not None and t - last <= timedelta(hours=DUR_GAP)
        if joined and v is not None and v <= limit:
            last = t
            continue
        if start is not None:
            warmed = joined and v is not None
            total = round((last - start).total_seconds() / 3600) + 1      # 含頭尾兩個整點
            if total >= min_hours and last >= hour:
                open_end = "" if warmed else f"（預報只看到 {md(last)}）"
                least = "" if warmed else "至少"
                if start >= hour:
                    text = f"竹東自 {md(start)}起連續{least}約 {total} 小時在 {limit}° 以下{open_end}"
                else:
                    done = round((hour - start).total_seconds() / 3600)
                    if head_unknown:            # 起點早於手上資料：不能把手上第一筆說成起點
                        least = "至少"
                        head = f"竹東最晚自 {md(start)}起已至少約 {done} 小時在 {limit}° 以下"
                    else:
                        head = f"竹東自 {md(start)}起已約 {done} 小時在 {limit}° 以下"
                    if warmed:
                        text = f"{head}、預計到 {md(last)}、整段{least}約 {total} 小時"
                    else:
                        text = f"{head}、整段{least}約 {total} 小時{open_end}"
                covers = bool(day) and start.date().isoformat() <= day <= last.date().isoformat()
                if covers or not day:
                    return text, covers
                first = first or (text, False)
            start = None
        if t is not None and v is not None and v <= limit:
            start = last = t
            head_unknown = i == 0
    return first


# 輻射冷卻三條件（任務 20261227-01）：清晨 00–06 時整段晴、風速都 ≤2 m/s、露點都 ≤10°C。
RAD_SKY = ("晴", "晴時多雲")
RAD_WIND = 2.0
RAD_DEW = 10.0


def _window(rows, key, start, end):
    """[start, end] 內的 (時間, 值)；前後半段都要有點、不得缺值，否則回 None。"""
    got = []
    for r in rows or []:
        try:
            t = datetime.fromisoformat(r["t"])
        except (KeyError, TypeError, ValueError):
            continue
        if start <= t <= end:
            got.append((t, _num(r.get(key))))
    mid = start + (end - start) / 2
    if not got or any(v is None for _, v in got) or min(got)[0] >= mid or max(got)[0] < mid:
        return None
    return got


def radiative_cooling(sec, day, now):
    """竹東逐時預報 → day（YYYY-MM-DD）清晨的輻射冷卻句。晴、風弱、乾三條件齊備才寫，缺一項或缺資料回 None。
    不論寫不寫都把三項實際值印進 log（瓜瓜 2026-12-27：之後調門檻要有依據）。"""
    def silent(why):
        print(f"輻射冷卻判定 {day}：{why}，不寫")

    if not isinstance(sec, dict) or not sec.get("data") or not sec.get("ok") or sec.get("stale"):
        return silent("竹東逐時預報缺或為舊資料")
    try:
        start = datetime.fromisoformat(f"{day}T00:00:00").replace(tzinfo=now.tzinfo)
        end = start + timedelta(hours=6)
        data = sec["data"]
        wind = _window(data.get("風速"), "WindSpeed", start, end)
        dew = _window(data.get("露點溫度"), "DewPoint", start, end)
        temps = _window(data.get("溫度"), "Temperature", start, end)
        sky, covered, gap = [], start, False
        for r in sorted(data.get("天氣現象") or [], key=lambda r: r.get("t") or ""):
            a = datetime.fromisoformat(r["t"])
            b = datetime.fromisoformat(r["end"]) if r.get("end") else a + timedelta(hours=3)
            if b > start and a < end:
                gap = gap or a > covered
                covered = max(covered, b)
                sky.append(r.get("Weather"))
    except (KeyError, TypeError, ValueError):
        return silent("資料格式讀不出")
    sky_ok = bool(sky) and not gap and covered >= end
    w = max(v for _, v in wind) if wind else None
    d = max(v for _, v in dew) if dew else None
    checks = (("天氣", "、".join(str(x) for x in sky) if sky_ok else "缺資料",
               sky_ok and all(x in RAD_SKY for x in sky)),
              ("風速最高", "缺資料" if w is None else f"{w:g} m/s", w is not None and w <= RAD_WIND),
              ("露點最高", "缺資料" if d is None else f"{d:g}°", d is not None and d <= RAD_DEW))
    values = "；".join(f"{n} {v}（{'符合' if ok else '不符'}）" for n, v, ok in checks)
    if not all(ok for _, _, ok in checks) or not temps:
        return silent(values + ("" if temps else "；氣溫缺資料"))
    lo = min(v for _, v in temps)
    print(f"輻射冷卻判定 {day}：{values}，寫")
    return f"明天清晨竹東 {lo:g}° 有輻射冷卻：天晴、風弱（{w:g} m/s 內）、空氣乾（露點 {d:g}° 內）"


def _day_after(iso):
    from datetime import date, timedelta
    try:
        return (date.fromisoformat(iso) + timedelta(days=1)).isoformat()
    except (TypeError, ValueError):
        return None


def high_drop(prev, cur):
    """相鄰兩天的高溫降幅（整數，降為正）。prev/cur 是 daily_series 的日資料。
    任一邊缺高溫、或兩天不是連續日，回 None——不顯示降幅，不各算各的。
    結論行與提前預警都只能用這個函式算降幅（2026-12-19：同一次推送出現 7° 與 9°）。"""
    from datetime import date
    try:
        if (date.fromisoformat(cur["date"]) - date.fromisoformat(prev["date"])).days != 1:
            return None
    except (KeyError, TypeError, ValueError):
        return None
    if prev.get("hi") is None or cur.get("hi") is None:
        return None
    return round(prev["hi"] - cur["hi"])


def tomorrow_drop(days, today_iso):
    """days（竹東鄉鎮一週日資料）裡「今日→明日」的高溫降幅；缺資料回 None。"""
    by = {d.get("date"): d for d in days or []}
    from datetime import date, timedelta
    try:
        nxt = (date.fromisoformat(today_iso) + timedelta(days=1)).isoformat()
    except (TypeError, ValueError):
        return None
    if today_iso not in by or nxt not in by:
        return None
    return high_drop(by[today_iso], by[nxt])


POP_SLOTS = ("今早", "今午", "今晚")   # 對應分布圖的 早／中／晚（06-12、12-18、18-24）


def pop_peak(pops):
    """[早,中,晚] 降雨機率 → (最大值, 時段標籤)；最大值同時出現在多段就都列（今午／今晚）。全缺回 None。"""
    if pops and len(pops) != len(POP_SLOTS):      # 不是早／中／晚三段（例如鄉鎮整日最大值）：只給數字，不標時段
        vals = [p for p in pops if p is not None]
        return (max(vals), "今日") if vals else None
    got = [(i, p) for i, p in enumerate(pops or []) if p is not None]
    if not got:
        return None
    top = max(p for _, p in got)
    return top, "／".join(POP_SLOTS[i] for i, p in got if p == top)


def slot_peak(slots):
    """[(時段名, 降雨機率或 None)] → (最大值, 時段標籤)；全缺回 None。"""
    got = [(n, p) for n, p in slots or [] if p is not None]
    if not got:
        return None
    top = max(p for _, p in got)
    return round(top), "／".join(n for n, p in got if p == top)


def headline(today, tomorrow=None, overview="", scope="竹苗", days=None, today_iso=None, taipei=None, slots=None, word=None):
    """一句話結論。today/tomorrow: 六區 regs（morning.regions 格式）。

    規則：概況文字含鋒面/東北季風就點名；竹苗與北桃降雨機率、溫度
    與明日變化組句。資料不足回 None（不硬湊、不擋部署）。
    """
    if not today:
        return None
    by = {r["name"]: r for r in today}
    home = by.get("竹、苗") or today[0]
    if home.get("hi") is None:
        return None
    parts = []
    ov = overview or ""
    if "鋒面" in ov:
        parts.append("鋒面影響")
    elif "東北季風" in ov or "東北風" in ov:
        parts.append("東北季風影響")
    named = slot_peak(slots)                  # 有分時段資料就講明哪個時段，避免和早報圖看似矛盾
    peak = named or pop_peak(home.get("pops"))
    pop, slot = peak if peak else (0, "")
    phrase = region_phrase(home)
    if word in LEVELS and phrase in LEVELS:   # 冷天以早報竹苗格的三級詞為準，兩邊不各說各話
        phrase = word
    if pop >= 60:
        parts.append(f"{scope}降雨機率{slot}最高 {pop}%" if named else f"{slot}{scope}降雨機率最高 {pop}%")
    elif pop >= 40:
        parts.append(f"{scope}{slot}有短暫雨機會（{pop}%），{phrase}")
    else:
        temp = f"高溫 {home['hi']}°" if home.get("lo") is None else f"{home['lo']}-{home['hi']}°"
        parts.append(f"{scope}{phrase}，{temp}")
    # 降幅只看竹東鄉鎮日資料（與提前預警同一函式、同一口徑）；沒有就不寫，不拿縣市區域值湊
    drop = tomorrow_drop(days, today_iso)
    nxt = _day_after(today_iso)
    tom_cold = cold_clause(taipei, nxt) if nxt else None
    cold_done = False
    if drop is not None:
        if drop >= DROP_MIN:
            parts.append(f"明天明顯轉涼，竹東高溫降約 {drop}°" + (f"，{tom_cold}" if tom_cold else ""))
            cold_done = True
        elif drop <= -DROP_MIN:
            parts.append(f"明天回暖，竹東高溫升約 {-drop}°")
    if not cold_done:
        # 沒有「明顯轉涼」句時，台北低溫達等級仍要點出（冷空氣已在或持續）：今天與明天取低的那天
        cands = [(taipei[d], lab, d) for lab, d in (("今天", today_iso), ("明天", nxt))
                 if d and cold_level((taipei or {}).get(d)) and _num(taipei[d]) is not None]
        if cands:
            _, lab, d = min(cands)
            parts.append(f"{lab}{cold_clause(taipei, d)}")
    return "；".join(parts) + "。"


def morning_headline(days, today_iso, taipei=None):
    """早報圖的結論行：只講明天轉涼與冷空氣分級，不重複六區格已有的今日天氣與溫度
    （瓜瓜 2026-12-24 去重裁決）。兩者都沒有就回 None，不湊句子。網站仍用 headline()。"""
    nxt = _day_after(today_iso)
    tom_cold = cold_clause(taipei, nxt) if nxt else None
    drop = tomorrow_drop(days, today_iso)
    if drop is not None and drop >= DROP_MIN:
        return f"明天明顯轉涼，竹東高溫降約 {drop}°" + (f"，{tom_cold}" if tom_cold else "") + "。"
    # 沒有明顯轉涼：台北低溫達等級仍要點出，今天與明天取低的那天
    cands = [(taipei[d], lab, d) for lab, d in (("今天", today_iso), ("明天", nxt))
             if d and cold_level((taipei or {}).get(d)) and _num(taipei[d]) is not None]
    if not cands:
        return None
    _, lab, d = min(cands)
    return f"{lab}{cold_clause(taipei, d)}。"


def daily_series(weekly):
    """一週預報（fetch.town_forecast 格式，逐 12 小時）→ 每日彙整。

    回 [{date, lo, hi, pop, rh, wx}]，依日期排序；缺值保留 None。
    """
    days = {}
    def rows(name, key):
        for r in (weekly or {}).get(name, []):
            t = r.get("t") or ""
            if len(t) >= 10:
                yield t[:10], r.get(key)
    for r in (weekly or {}).get("最低溫度", []):        # 低溫歸清晨那天（low_date），其他要素用開始日
        date, v = low_date(r), r.get("MinTemperature")
        if not date:
            continue
        d = days.setdefault(date, {"date": date, "lo": None, "hi": None, "pop": None, "rh": None, "wx": []})
        v = _num(v)
        if v is not None:
            d["lo"] = v if d["lo"] is None else min(d["lo"], v)
    for date, v in rows("最高溫度", "MaxTemperature"):
        d = days.setdefault(date, {"date": date, "lo": None, "hi": None, "pop": None, "rh": None, "wx": []})
        v = _num(v)
        if v is not None:
            d["hi"] = v if d["hi"] is None else max(d["hi"], v)
    for date, v in rows("12小時降雨機率", "ProbabilityOfPrecipitation"):
        d = days.setdefault(date, {"date": date, "lo": None, "hi": None, "pop": None, "rh": None, "wx": []})
        v = _num(v)
        if v is not None:
            d["pop"] = v if d["pop"] is None else max(d["pop"], v)
    for date, v in rows("平均相對濕度", "RelativeHumidity"):
        d = days.setdefault(date, {"date": date, "lo": None, "hi": None, "pop": None, "rh": None, "wx": []})
        v = _num(v)
        if v is not None:
            d["rh"] = v if d["rh"] is None else max(d["rh"], v)
    for date, v in rows("天氣現象", "Weather"):
        d = days.setdefault(date, {"date": date, "lo": None, "hi": None, "pop": None, "rh": None, "wx": []})
        if v:
            d["wx"].append(v)
    return [days[k] for k in sorted(days)]


def outlook_trigger(days):
    """週展望是否值得產圖/推播：明顯變化才做，平常不吵。

    觸發：未來 7 天內任一日高溫較前一日降 >=4°、低溫 <=15°、
    或降雨機率 >=60%。回 (是否觸發, 理由清單)。
    """
    reasons = []
    for prev, cur in zip(days, days[1:]):
        drop = high_drop(prev, cur)
        if drop is not None and drop >= DROP_MIN:
            reasons.append(f"{cur['date'][5:]} 高溫降約 {drop}°")
    for d in days[1:]:
        if d.get("lo") is not None and d["lo"] <= 15:
            reasons.append(f"{d['date'][5:]} 低溫下探 {round(d['lo'])}°")
            break
    for d in days[1:]:
        if d.get("pop") is not None and d["pop"] >= 60:
            reasons.append(f"{d['date'][5:]} 降雨機率 {round(d['pop'])}%")
            break
    return bool(reasons), reasons


WARN_LOW = 13          # 提前預警的低溫門檻（°C，含）


def early_warning(days, today=None, county_pops=None, taipei=None):
    """提前 2-3 天預警文字；無明顯事件回 None。

    事件：未來 1-3 天低溫 <=13°（20261229-01 由 15° 改）、單日高溫降 >=4°、降雨機率 >=60%
    且較今日上升 >=30 個百分點。回傳含事件日期的 dict 供去重。

    措辭分級（修正包3，2026-12-15 實測教訓）：提醒只提實際觸發的
    原因——只有低溫就只提保暖，降雨只講機率事實、不寫叫人準備雨具的話（20261229-01），
    降溫提降幅。舊版固定寫「留意保暖與降雨」，12/16 降雨機率
    僅 0%/20% 也提降雨，屬過度警示、傷信任。
    """
    if len(days) < 2:
        return None
    # 修正包6：鄉鎮一週降雨機率只涵蓋約 3 天、之後為 None（如 12/20），
    # 缺值時回退縣市（竹苗）降雨機率 county_pops={date: pop}，不漏降雨提醒。
    county_pops = county_pops or {}
    def pop_of(d):
        return d.get("pop") if d.get("pop") is not None else county_pops.get(d.get("date"))
    base_pop = pop_of(days[0]) or 0
    hits = []
    # 任務 20270101-01：已在進行的寒冷不以未來某日當新起點重推；只有轉冷、再降 2° 以上、冷空氣升級才講
    def rank_of(d):
        return COLD_RANK.get(cold_level((taipei or {}).get(d.get("date"))), 0)
    spell = days[0]["lo"] if days[0].get("lo") is not None and days[0]["lo"] <= WARN_LOW else None
    level = rank_of(days[0])
    for prev, cur in zip(days, days[1:4]):
        tags, advice, marks = [], [], {}
        low = cur.get("lo")
        new_low = low is not None and low <= WARN_LOW and (spell is None or low <= spell - WARN_UPGRADE["lo"])
        new_cold = rank_of(cur) > level
        # spell＝這波寒冷上次講過（或今天）的低溫；每天慢降 1° 累積滿 2° 仍會講
        spell = (low if new_low else spell) if low is not None and low <= WARN_LOW else None
        level = rank_of(cur)
        if new_low:
            tags.append(f"低溫約 {round(cur['lo'])}°")
            advice.append("注意保暖")
            marks["lo"] = round(cur["lo"])
        drop = high_drop(prev, cur)
        if drop is not None and drop >= DROP_MIN:
            tags.append(f"高溫降約 {drop}°")
            if "注意保暖" not in advice:
                advice.append("留意降溫、適時添衣")
            marks["drop"] = drop
        tc = cold_clause(taipei, cur.get("date"))      # 冷空氣等級只看台北預報低溫；沒資料就不寫等級
        if tc and new_cold:
            tags.append(tc)
            if "注意保暖" not in advice:
                advice.insert(0, "注意保暖")
            marks["cold"] = COLD_RANK[cold_level((taipei or {}).get(cur.get("date")))]
        cpop = pop_of(cur)
        if cpop is not None and cpop >= 60 and cpop - base_pop >= 30:
            tags.append(f"降雨機率升至 {round(cpop)}%")
            marks["rain"] = round(cpop)
        if tags:
            hits.append((cur["date"], tags, advice, marks))
    if not hits:
        return None
    # 修正包5（2026-12-16 Liu 拍板）：窗口內所有達門檻事件多筆並列，
    # 不再只取最早一筆——舊版 12/17 低溫遮住 12/19 降雨機率 80%。
    # 同一天的低溫/降溫/降雨已在上面合併成一筆，不重複列。
    items = []
    for date, tags, advice, marks in hits:
        label = f"{int(date[5:7])}/{int(date[8:10])}"
        items.append({"date": date, "marks": marks,
                      "text": f"{label} 竹東一帶將有明顯變化（{'、'.join(tags)}）"
                              + (f"，請{'，'.join(advice)}" if advice else "") + "。"})
    lines = "\n".join("・" + it["text"] for it in items)
    return {"date": items[0]["date"], "items": items,
            "text": f"天氣提前預警：\n{lines}\n資料：中央氣象署一週預報。"}


# ---- 提前預警去重（瓜瓜 2026-12-29 09:11 裁決第 4 點）----
# 去重鍵與文案無關：每筆預警記成「目標日期 × 種類 → 嚴重程度」。
# 種類：lo 竹東低溫°、drop 高溫降幅°、cold 台北冷空氣等級（1 大陸冷氣團、2 強烈、3 寒流）、rain 降雨機率%。
# 同一天同一種類已推過，只有「升級」才再推；新種類或新日期一定推。
COLD_RANK = {"大陸冷氣團": 1, "強烈大陸冷氣團": 2, "寒流": 3}
WARN_UPGRADE = {"lo": 2, "drop": 3, "cold": 1, "rain": 20}   # 升級門檻（施工者自訂，待瓜瓜裁決）
_LOWER_IS_WORSE = {"lo"}


def warn_marks_from_text(text, today):
    """舊版只記全文的已推紀錄 → (日期, marks)。讀不出日期回 (None, {})。
    年份：用今天推，相差超過半年就算前後一年（跨年 1/1 這類）。"""
    import re
    from datetime import date as _d
    m = re.search(r"(\d{1,2})/(\d{1,2}) 竹東一帶", text or "")
    if not m:
        return None, {}
    mon, day = int(m.group(1)), int(m.group(2))
    try:
        cand = _d(today.year, mon, day)
    except ValueError:
        return None, {}
    if (cand - today).days > 182:
        cand = cand.replace(year=cand.year - 1)
    elif (today - cand).days > 182:
        cand = cand.replace(year=cand.year + 1)
    marks = {}
    for key, pat in (("lo", r"低溫約 (-?\d+)°"), ("drop", r"高溫降約 (\d+)°"),
                     ("rain", r"降雨機率升至 (\d+)%")):
        g = re.search(pat, text)
        if g:
            marks[key] = int(g.group(1))
    g = re.search(r"預報達(寒流|強烈大陸冷氣團|大陸冷氣團)", text)
    if g:
        marks["cold"] = COLD_RANK[g.group(1)]
    return cand.isoformat(), marks


def warn_item_marks(item, today):
    """一筆預警的 (日期, marks)；新版直接用 item["marks"]，舊 state 沒有就從文字讀。"""
    if isinstance(item.get("marks"), dict) and item.get("date"):
        return item["date"], dict(item["marks"])
    date, marks = warn_marks_from_text(item.get("text"), today)
    return item.get("date") or date, marks


def warn_is_fresh(date, marks, sent):
    """sent={日期: {種類: 已推過最嚴重的值}}。有新種類或任一種類升級回 True。"""
    old = (sent or {}).get(date) or {}
    for k, v in marks.items():
        if k not in old:
            return True
        step = WARN_UPGRADE.get(k, 1)
        if (old[k] - v if k in _LOWER_IS_WORSE else v - old[k]) >= step:
            return True
    return False


def warn_merge(sent, date, marks):
    """把剛推的 marks 併進 sent（同種類留較嚴重的值），回新 dict。"""
    out = {d: dict(m) for d, m in (sent or {}).items()}
    cur = out.setdefault(date, {})
    for k, v in marks.items():
        if k not in cur:
            cur[k] = v
        else:
            cur[k] = min(cur[k], v) if k in _LOWER_IS_WORSE else max(cur[k], v)
    return out


def warn_sent_marks(state, today):
    """state 裡的已推紀錄（新版 warning_sent_marks＋舊版全文 warning_sent_items）合成一份，
    並丟掉今天以前的日期（預警只看未來，不讓紀錄一直長）。"""
    sent = {}
    for text in state.get("warning_sent_items") or []:
        date, marks = warn_marks_from_text(text, today)
        if date:
            sent = warn_merge(sent, date, marks)
    for date, marks in (state.get("warning_sent_marks") or {}).items():
        sent = warn_merge(sent, date, marks)
    keep = today.isoformat()
    return {d: m for d, m in sent.items() if d >= keep}


def _font(size, weight="Regular"):
    from PIL import ImageFont
    for path, idx in ((f"/usr/share/fonts/opentype/noto/NotoSansCJK-{weight}.ttc", 3),
                      (f"/usr/share/fonts/truetype/noto/NotoSansCJK-{weight}.ttc", 0)):
        try:
            return ImageFont.truetype(path, size, index=idx)
        except Exception:
            continue
    raise OSError("找不到 Noto Sans CJK 字型")


def _temp_color(t):
    if t is None:
        return "#E8EDF5"
    if t <= 15:
        return "#7FB3E8"
    if t <= 20:
        return "#A8D8EA"
    if t <= 25:
        return "#F6E7B4"
    if t <= 29:
        return "#F9C784"
    return "#F1948A"


# 修正包7（方案A2，Liu 2026-12-17 選定）：氣溫底下那行字是重點——
# 分布天氣字約溫度 70%、展望竹東降雨字約溫度 84%，全部粗體深色；
# 格子加高、展望一天一列大卡，頁面變長可接受，資訊全保留。
DIST_TEMP_PT, DIST_WX_PT = 58, 40
OUT_HOME_TEMP_PT, OUT_HOME_RAIN_PT, OUT_REGION_PT = 62, 52, 36


def _fit_font(d, text, size, max_w, weight="Bold"):
    """字太長就縮到塞得下（下限 24），不溢出格子。"""
    while size > 24:
        f = _font(size, weight)
        if d.textlength(text, font=f) <= max_w:
            return f
        size -= 2
    return _font(24, weight)


def render_distribution(path, periods, stamp):
    """溫度/天氣分布圖（A2 直式大字版）：四時段 × 六區，格子加高，
    氣溫底下的天氣字放大粗體（40pt，約溫度 58pt 的 70%）。
    periods: [(時段名, [ {name, temp, wx}, ...六區 ]), ...]
    失敗（缺 Pillow/字型/資料）回 False，不丟例外、不擋部署。
    """
    try:
        from PIL import Image, ImageDraw
        if not periods or any(len(rows) < 5 for _, rows in periods):
            return False
        W = 1080
        box_h, label_h, gap = 218, 64, 28
        H = 96 + 24 + len(periods) * (label_h + box_h + gap) + 64
        img = Image.new("RGB", (W, H), BG)
        d = ImageDraw.Draw(img)
        d.rectangle([0, 0, W, 96], fill=BLUE)
        d.text((32, 48), "溫度與天氣分布", font=_font(44, "Bold"), fill="#FFFFFF", anchor="lm")
        d.text((W - 32, 48), stamp, font=_font(28), fill="#FFFFFF", anchor="rm")
        y = 120
        for label, rows in periods:
            d.text((32, y + 24), label, font=_font(38, "Bold"), fill=INK, anchor="lm")
            y += label_h
            bw = (W - 64 - (len(rows) - 1) * 12) // len(rows)
            for i, r in enumerate(rows):
                x = 32 + i * (bw + 12)
                # 竹、苗是 Liu 所在區，底色加深標重點（A2 預覽）
                fill = "#B9D4F2" if r["name"] == "竹、苗" else _temp_color(r.get("temp"))
                d.rounded_rectangle([x, y, x + bw, y + box_h], radius=20,
                                    fill=fill, outline=LINE, width=2)
                cx = x + bw // 2
                d.text((cx, y + 42), r["name"], font=_font(36, "Bold"), fill=INK, anchor="mm")
                temp = "–" if r.get("temp") is None else f"{round(r['temp'])}°"
                if r.get("temp") is not None and r.get("hi") is not None and round(r["hi"]) != round(r["temp"]):
                    temp = f"{round(r['temp'])}–{round(r['hi'])}°"      # 區內最低到最高；底色取低溫端
                d.text((cx, y + 112), temp, font=_fit_font(d, temp, DIST_TEMP_PT, bw - 14), fill=INK, anchor="mm")
                wx = (r.get("wx") or "").strip()
                if wx:
                    d.text((cx, y + 178), wx,
                           font=_fit_font(d, wx, DIST_WX_PT, bw - 16), fill=INK, anchor="mm")
            y += box_h + gap
        d.text((W // 2, H - 32), "資料來源：中央氣象署縣市預報（各區溫度為區內縣市最低到最高），僅供參考",
               font=_font(24), fill=SUB, anchor="mm")
        img.save(path, "JPEG", quality=88, optimize=True)
        return True
    except Exception:
        return False


def _outlook_region_lines(region_days, date):
    """某日六區大字列（每行兩區）；全無資料回單行明標，不編造。"""
    parts = []
    for name, days in region_days:
        day = next((x for x in days if x["date"] == date), None)
        short = name.replace("、", "")
        if day is None or (day.get("lo") is None and day.get("hi") is None):
            parts.append(f"{short}無資料")
        else:
            pop = "雨 –" if day.get("pop") is None else f"雨{round(day['pop'])}%"
            parts.append(f"{short}{round(day['lo'])}-{round(day['hi'])}° {pop}")
    if all(p.endswith("無資料") for p in parts):
        return ["各區：預報未涵蓋（無資料）"]
    return ["・".join(parts[i:i + 2]) for i in range(0, len(parts), 2)]


def render_outlook(path, region_days, stamp, reasons=None):
    """週展望圖（A2 直式大字版）：一天一列大卡，左日期、竹東溫度降雨大字
    （降雨 52pt，約溫度 62pt 的 84%）、六區在下方大字列（36pt 粗體）。
    region_days: [(列名, [ {date, lo, hi, pop}, ... ]), ...]，第一列為主角
    （竹東鄉鎮一週，缺時為竹、苗），其餘為六區。涵蓋外明標無資料。
    失敗回 False，不擋部署。
    """
    try:
        from PIL import Image, ImageDraw
        if not region_days or not region_days[0][1]:
            return False
        home_name, home_days = region_days[0]
        regions = region_days[1:]
        dates = [d["date"] for d in max((days for _, days in region_days), key=len)[:7]]
        home_by = {d["date"]: d for d in home_days}
        cards = []
        for date in dates:
            lines = _outlook_region_lines(regions, date) if regions else []
            cards.append((date, home_by.get(date), lines))
        W = 1080
        reason_h = 64 if reasons else 16
        card_hs = [150 + len(lines) * 56 + 28 for _, _, lines in cards]
        H = 96 + reason_h + sum(card_hs) + (len(cards) - 1) * 20 + 72
        img = Image.new("RGB", (W, H), BG)
        d = ImageDraw.Draw(img)
        d.rectangle([0, 0, W, 96], fill=TEAL)
        d.text((32, 48), "未來七日展望", font=_font(44, "Bold"), fill="#FFFFFF", anchor="lm")
        d.text((W - 32, 48), stamp, font=_font(28), fill="#FFFFFF", anchor="rm")
        y = 96
        if reasons:
            text = "變化重點：" + "；".join(reasons[:3])
            d.text((32, y + 34), text, font=_fit_font(d, text, 34, W - 64), fill=RED, anchor="lm")
            y += reason_h
        else:
            y += reason_h
        for (date, home, lines), card_h in zip(cards, card_hs):
            dt = datetime.fromisoformat(date)
            d.rounded_rectangle([24, y, W - 24, y + card_h], radius=24,
                                fill=CARD, outline=LINE, width=2)
            d.rounded_rectangle([44, y + 24, 244, y + card_h - 24], radius=20, fill="#E3ECFB")
            d.text((144, y + 72), f"{dt:%m/%d}", font=_font(48, "Bold"), fill=BLUE, anchor="mm")
            d.text((144, y + 128), f"週{'一二三四五六日'[dt.weekday()]}",
                   font=_font(32), fill=SUB, anchor="mm")
            x = 280
            d.text((x, y + 66), home_name.replace("、", ""), font=_font(40, "Bold"),
                   fill=TEAL, anchor="lm")
            if home is None or (home.get("lo") is None and home.get("hi") is None):
                d.text((x + 150, y + 66), "無資料", font=_font(OUT_HOME_TEMP_PT, "Bold"),
                       fill=SUB, anchor="lm")
            else:
                temp = f"{round(home['lo'])}-{round(home['hi'])}°"
                d.text((x + 150, y + 66), temp, font=_font(OUT_HOME_TEMP_PT, "Bold"),
                       fill=INK, anchor="lm")
                pop = home.get("pop")
                rain = "雨 –" if pop is None else f"雨 {round(pop)}%"
                d.text((W - 56, y + 66), rain, font=_font(OUT_HOME_RAIN_PT, "Bold"),
                       fill=RED if (pop or 0) >= 60 else SUB, anchor="rm")
            ly = y + 150
            for line in lines:
                d.text((x, ly + 20), line,
                       font=_fit_font(d, line, OUT_REGION_PT, W - x - 48),
                       fill=INK if "未涵蓋" not in line else SUB, anchor="lm")
                ly += 56
            y += card_h + 20
        d.text((W // 2, H - 36), "竹東為鄉鎮預報、各區取區內最低到最高；無資料＝未涵蓋。來源：中央氣象署，僅供參考",
               font=_fit_font(d, "竹東為鄉鎮預報、各區取區內最低到最高；無資料＝未涵蓋。來源：中央氣象署，僅供參考",
                              24, W - 48, "Regular"), fill=SUB, anchor="mm")
        img.save(path, "JPEG", quality=88, optimize=True)
        return True
    except Exception:
        return False
