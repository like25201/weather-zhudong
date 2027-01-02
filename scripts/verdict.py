#!/usr/bin/env python3
"""晚報圖卡的當天狀態判定（任務 20261228-01）：主標一句、依據一行、雨區寫法、之後兩天標籤。
只吃 evening.compose 算好的欄位，不抓資料、不補值；缺欄位就用較保守的講法。

每個詞的依據：
  晴朗／陰天／雷陣雨／陣雨  氣象署竹東逐時「天氣現象」（明天 6–18 時）
  濕冷  冷天（含寒流類）跟六區「竹、苗」格同一套三級（見 level_word）；非冷天見 mild_wet_cold
  濕涼  非冷天、高溫 ≤22°、有易雨時段但未達濕冷條件
  乾冷／寒冷（乾濕未定）  冷天的另外兩級，同上
  悶熱  高溫 ≥30° 且白天平均相對濕度 ≥70%
  風和  不使用（卡上規定要有風速依據；主標不需要這個詞）
"""
import eveningcard
import insights

SLOT_NAMES = ("清晨", "上午", "下午", "晚上")
RAIN_LOW = 20        # 四時段最高 ≤ 此值 → 雨壓成一行
RAIN_HIGH = 50       # 全天雨／時段雨的「易雨」門檻
RAIN_DRY = 30        # 時段雨、午後雨的「相對乾」上限
PM_RAIN = 60         # 午後雨型的下午門檻
FELT_HOT = 35        # 極端炎熱（下午體感）
HOT_HI = 30          # 高溫達此值，體感改看下午最高
WET_COLD_HI = 22     # 高溫 ≤ 此值的全天雨才寫濕冷
CHANGE = 4           # 明天高溫比今天降／升達此值
BIG_DIFF = 10        # 大溫差
NICE = (22, 28)      # 晴朗舒適的高溫範圍
COOL_LO = 20         # 低溫 ≤ 此值才寫「早晚稍涼」
MUGGY_RH = 70
OUT_STEP = 3         # 之後兩天：高溫差達此值才寫回升／轉冷


def hot(card):
    return card.get("hi") is not None and card["hi"] >= HOT_HI


def _sky(wx):
    """白天天氣現象 → '晴'（晴／多雲為主）、'陰'（陰為主）或 None。"""
    if not wx:
        return None
    if sum("陰" in w for w in wx) * 2 > len(wx):
        return "陰"
    if all("陰" not in w and "雨" not in w and ("晴" in w or "多雲" in w) for w in wx):
        return "晴"
    return None


def rain_line(pops):
    """四時段都有值且最高 ≤20% → 一行文字；否則 None（展開四格）。"""
    if len(pops) != 4 or any(p is None for p in pops) or max(pops) > RAIN_LOW:
        return None
    lo, hi = min(pops), max(pops)
    return f"降雨機率低（全天 {hi}%）" if lo == hi else f"降雨機率低（全天 {lo}–{hi}%）"


def all_day(pops):
    return len(pops) == 4 and all(p is not None and p >= RAIN_HIGH for p in pops)


def pm_rain(pops):
    return (len(pops) == 4 and pops[1] is not None and pops[2] is not None
            and pops[2] >= PM_RAIN and pops[1] <= RAIN_DRY)


def part_rain(pops):
    """時段雨（最高 ≥50 且最低 ≤30）→ 講明時段窗的句子；不成立回 None。"""
    got = [p for p in pops if p is not None]
    if len(pops) != 4 or not got or max(got) < RAIN_HIGH or min(got) > RAIN_DRY:
        return None
    wet = [i for i, p in enumerate(pops) if p is not None and p >= RAIN_HIGH]
    full = len(got) == 4
    if full and wet in ([0, 1], [1]):
        return "上午易雨，下午雨勢趨緩"
    if full and wet == [0]:
        return "清晨易雨，上午起雨勢趨緩"
    if full and wet == list(range(wet[0], 4)):
        return f"{SLOT_NAMES[wet[0]]}起轉雨"
    return "、".join(SLOT_NAMES[i] for i in wet) + "易雨"


def level_word(card, top):
    """晚報結論的三級詞（任務 20270102-03）：和六區「竹、苗」格同一個詞；格子不是三級詞但竹東是冷天，
    就用同一套降雨機率門檻判竹東。非冷天回 None（沿用原講法）。top＝竹東明天最高降雨機率。
    明天的夜裡還沒到，晚報沒有夜雨觀測可用。"""
    cell = next((r.get("word") for r in card.get("regions") or [] if r.get("name") == "竹、苗"), None)
    hi = card.get("hi")
    if cell in ("乾冷", "寒冷") or (hi is not None and insights.cold_day(card.get("lo"), hi)):
        return cell if cell in insights.LEVELS else insights.cold_word(top)
    return None


def level_label(word):
    return "寒冷（乾濕未定）" if word == "寒冷" else word


def mild_wet_cold(pop, lo, hi, rh, wx):
    """非冷天能不能寫濕冷（任務 20270102-03）：整天降雨機率 ≥ insights.WET_POP，且不比六區非冷天
    合併格寬鬆（低溫端 ≤17°、濕度 ≥80%、過半時段天氣現象含「雨」）；高溫另限 ≤22°。缺任一項不寫。"""
    if None in (pop, lo, hi, rh) or not wx:
        return False
    return (pop >= insights.WET_POP and hi <= WET_COLD_HI and lo <= 17 and rh >= 80
            and sum("雨" in str(w) for w in wx) * 2 > len(wx))


def judge(card):
    """回傳 {state, head, basis, rain}。state 是任務卡的九種狀態編號 1–8（9＝資料不完整，另外標）。
    head 只取最高一級；basis 是沒被主標講掉的次級依據。"""
    pops = card.get("pop_values") or []
    got = [p for p in pops if p is not None]
    top = max(got) if got else None
    lo, hi = card.get("lo"), card.get("hi")
    diff = None if lo is None or hi is None else hi - lo
    today = card.get("today_hi")
    change = None if today is None or hi is None else hi - today
    taipei = card.get("taipei_low")
    level = insights.cold_level(taipei)
    lasting, radiative = card.get("lasting"), card.get("radiative")
    wx = card.get("wx") or []
    sky = _sky(wx)
    felt_hi = card.get("felt_high")
    wet = top is not None and top >= RAIN_HIGH
    alert = (card.get("alert") or {}).get("state") == "active"
    thunder = "雷陣雨" if any("雷" in w for w in wx) else "陣雨"
    used = set()

    word = level_word(card, top)
    # 主標的濕詞：冷天看三級詞；非冷天高溫 ≤22° 寫濕冷（整天雨達門檻）或濕涼
    if word:
        damp = "濕冷" if word == "濕冷" else None
    elif hi is not None and hi <= WET_COLD_HI:
        whole = min(pops) if len(pops) == 4 and len(got) == 4 else None
        damp = "濕冷" if mild_wet_cold(whole, lo, hi, card.get("rh"), wx) else "濕涼"
    else:
        damp = None
    heavy = level in ("寒流", "強烈大陸冷氣團")
    # 低溫持續段不含明天時不佔主標，仍寫在依據行（瓜瓜 2026-12-30 07:45）
    holds = bool(lasting) and card.get("lasting_covers", True)
    if heavy or holds:
        state, head = 4, level if heavy else "低溫持續"
        used.add("cold" if heavy else "lasting")
        if word == "濕冷" or (word is None and wet and damp):
            head += damp
        else:
            if "嚴寒" in (card.get("felt") or ""):
                head += "來襲，清晨嚴寒" if "清晨" in card["felt"] else "來襲，體感嚴寒"
            else:
                head += "來襲" if heavy else ""
            if word:
                head += "，" + level_label(word)
    elif all_day(pops) and change is not None and change <= -CHANGE:
        # 任務卡狀態 6 的雨量同時符合全天雨：依拍板預覽，以轉冷為主標、濕冷併在同一句
        state, head = 6, "明天明顯轉冷，整天" + (damp or "易雨")
        if word and not damp:
            head += "，" + level_label(word)
        used.add("change")
    elif all_day(pops):
        state = 2
        head = (f"全天易雨、{damp}" if damp else "全天易雨") + "，沒有明顯雨停空檔"
        if word and not damp:
            head += "，" + level_label(word)
    elif pm_rain(pops):
        state, head = 7, ("上午炎熱，" if hot(card) else "") + f"下午易有{thunder}"
    elif felt_hi is not None and felt_hi >= FELT_HOT:
        state, head = 7, "極端炎熱，下午留意防熱"
    elif change is not None and abs(change) >= CHANGE:
        state, head = 6, "明天明顯轉冷" if change < 0 else "明天明顯回暖"
        if wet:
            head += "，部分時段易雨"
        used.add("change")
    elif part_rain(pops):
        state, head = 3, part_rain(pops)
    elif radiative:
        state = 5
        head = "清晨輻射冷卻，白天回暖，溫差大" if diff is not None and diff >= BIG_DIFF else "清晨輻射冷卻"
    elif diff is not None and diff >= BIG_DIFF:
        state, head = 5, "早晚偏涼、白天回暖，溫差大" if lo <= COOL_LO else "早晚溫差大"
    elif level:
        state, head = 8, f"{level}影響，" + (level_label(word) if word else "早晚偏冷")
        used.add("cold")
    elif wet:
        state, head = 8, "降雨機率偏高"   # 只講降雨事實，不寫帶傘（12/29 09:11 裁決第 1 點）
    elif sky == "晴" and top is not None and top <= RAIN_LOW and hi is not None and NICE[0] <= hi <= NICE[1]:
        state, head = 1, "晴朗舒適" + ("，早晚稍涼" if lo is not None and lo <= COOL_LO else "")
    elif hot(card) and (card.get("rh") or 0) >= MUGGY_RH and top is not None and top <= RAIN_DRY:
        state, head = 8, "悶熱無明顯降雨"
    else:
        word = "陰天為主" if sky == "陰" else "晴到多雲" if sky == "晴" else ""
        if top is None:
            head = word or "明天降雨資料不齊"
        else:
            head = (word + "，" if word else "") + "雨機率不高"
        state = 8
    if alert:
        state = 4
        if not (heavy or holds):
            head = "低溫特報生效中" + ("，全天易雨" if all_day(pops) else "") + (f"，{level_label(word)}" if word else "")
            used.discard("cold")

    basis = []
    if level and "cold" not in used:
        basis.append(f"台北預報低溫 {taipei:g}°（{level}）")
    elif level:
        basis.append(f"台北預報低溫 {taipei:g}°")
    if lasting:
        basis.append("，".join(eveningcard.lasting_lines(lasting)))
    if change is not None and abs(change) >= CHANGE:
        basis.append(f"高溫比今天{'低' if change < 0 else '高'} {abs(change):g}°（今天預報 {today:g}°）")
    if radiative:
        proof = radiative.partition("：")[2] or radiative
        basis.append(proof if "輻射冷卻" in head else f"清晨輻射冷卻（{proof}）")
    return {"state": state, "head": head, "basis": "；".join(basis), "rain": rain_line(pops)}


def outlook(tomorrow, later):
    """之後兩天標籤。tomorrow、later 是 insights.daily_series 的日資料（later＝明天之後第二天）。
    缺高溫就不寫標籤。"""
    if not tomorrow or not later or tomorrow.get("hi") is None or later.get("hi") is None:
        return ""
    diff = later["hi"] - tomorrow["hi"]
    before, after = tomorrow.get("pop"), later.get("pop")
    clearing = before is not None and after is not None and before >= RAIN_HIGH and after <= RAIN_DRY
    if diff <= -OUT_STEP:
        return "明顯轉冷"
    if clearing and diff > 0:
        return "轉晴回暖"
    if diff >= OUT_STEP:
        return "高溫回升"
    if before is not None and after is not None and before >= RAIN_HIGH and after >= RAIN_HIGH:
        if insights.cold_day(later.get("lo"), later["hi"]):    # 冷天照三級：兩天都要達濕冷門檻
            damp = min(before, after) >= insights.WET_POP
        else:
            damp = all(mild_wet_cold(d.get("pop"), d.get("lo"), d.get("hi"), d.get("rh"), d.get("wx"))
                       for d in (tomorrow, later))
        return "持續濕冷" if damp else "持續有雨"
    return "天氣穩定"


def log_line(card):
    """調門檻用的依據：狀態編號＋觸發值。"""
    v = lambda x, unit="": "缺" if x is None else f"{x:g}{unit}"
    pops = "/".join(v(p) for p in card.get("pop_values") or []) or "缺"
    alert = card.get("alert") or {}
    light = {"active": alert.get("color"), "none": "無", "unknown": "查詢失敗"}.get(alert.get("state"), "缺")
    lo, hi = card.get("lo"), card.get("hi")
    missing = [n for n, bad in (("特報", alert.get("state") == "unknown"), ("體感", not card.get("card_felt")),
                                ("氣溫", hi is None)) if bad]
    return (f"晚報狀態 {card['verdict']['state']}" + (f"（9 資料不完整：{'、'.join(missing)}）" if missing else "")
            + f"｜雨四時段 {pops}｜台北低溫 {v(card.get('taipei_low'), '°')}｜特報 {light}"
            + f"｜溫差 {v(None if lo is None or hi is None else hi - lo, '°')}｜今天高溫 {v(card.get('today_hi'), '°')}"
            + f"｜體感 {card.get('card_felt') or '缺'}")
