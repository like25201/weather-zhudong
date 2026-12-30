#!/usr/bin/env python3
"""預警圖：低溫特報表（六區 × 四欄），達提前預警門檻才產圖推播。

版式見 repo 根目錄 STANDARD.md，改版式先改標準再改程式。
資料口徑：氣象署縣市一週預報，各地區為所屬縣市的最低溫到最高溫；竹東取鄉鎮預報。
某區有縣市缺資料時，只用有資料的縣市算，該格標「缺 N 縣市」；只有竹苗整區缺（含全部都缺）
才整張不出圖（預警文字照推），不編造（瓜瓜 2026-12-30 任務 20261230-01）。
"""
from datetime import date, timedelta

import insights

BG, CARD, INK, SUB, LINE = "#F2F5FB", "#FFFFFF", "#142038", "#55627D", "#D9E1EF"
BLUE, RED, SEL = "#1747A6", "#C62828", "#E3ECFB"
WEEK = "一二三四五六日"
# 全站唯一的分區（morning.REGIONS 就是這份）；澎湖、金馬不列（瓜瓜 2026-12-30 任務 20261230-01）
REGIONS = [("北、桃", ["臺北市", "新北市", "桃園市"]),
           ("竹、苗", ["新竹市", "新竹縣", "苗栗縣"]),          # 竹東在這一格
           ("中～嘉", ["臺中市", "彰化縣", "南投縣", "雲林縣", "嘉義市", "嘉義縣"]),
           ("南高屏", ["臺南市", "高雄市", "屏東縣"]),        # 2026-12-29 任務卡 20261229-01：屏東高溫不再拉歪中部
           ("基、宜", ["基隆市", "宜蘭縣"]),
           ("花、東", ["花蓮縣", "臺東縣"])]
HOME_REGION = "竹、苗"
FILL = {"有雨": "#A9D8F0", "短暫雨": "#D5ECF8", "晴": "#FFE9A8", "多雲": "#E6EAF2", "陰": "#D9DEE8"}


def _font(size, weight="Bold"):
    from PIL import ImageFont
    for path, idx in ((f"/usr/share/fonts/opentype/noto/NotoSansCJK-{weight}.ttc", 3),
                      (f"/usr/share/fonts/truetype/noto/NotoSansCJK-{weight}.ttc", 0)):
        try:
            return ImageFont.truetype(path, size, index=idx)
        except Exception:
            continue
    raise OSError("找不到 Noto Sans CJK 字型")


def county_day(el, day):
    """某縣市某日 → (低, 高, 下雨時段數 0–2, 天空 晴/多雲/陰)；缺任一項回 None。"""
    def vals(name, key):
        return [r[key] for r in el.get(name, []) if (r.get("t") or "").startswith(day) and r.get(key) not in (None, "")]
    lo = [r["MinTemperature"] for r in el.get("最低溫度", [])            # 低溫歸清晨那天
          if insights.low_date(r) == day and r.get("MinTemperature") not in (None, "")]
    hi = vals("最高溫度", "MaxTemperature")
    wx = vals("天氣現象", "Weather")
    if not (lo and hi and wx):
        return None
    sky = "晴" if "晴" in wx[0] else "多雲" if wx[0].startswith("多雲") else "陰"
    return min(map(float, lo)), max(map(float, hi)), min(2, sum("雨" in w for w in wx)), sky


def region_cell(data, names, days):
    """地區某欄（一或兩天）→ (低, 高, 天氣詞)；任一縣市任一天缺就回 None。"""
    per = []
    for n in names:
        got = [county_day(data.get(n, {}), d) for d in days]
        if any(g is None for g in got):
            return None
        per.append(got)
    lo = int(min(g[0] for c in per for g in c) + 0.5)          # 區內最低到最高，和早晚報同口徑
    hi = int(max(g[1] for c in per for g in c) + 0.5)
    rain = sum(max(g[2] for g in c) for c in per) / len(per)
    skies = [g[3] for c in per for g in c]
    word = "有雨" if rain >= 1.5 else "短暫雨" if rain >= 0.5 else max(("晴", "多雲", "陰"), key=skies.count)
    return lo, hi, word


def partial_cell(data, names, days):
    """低溫特報表用：只算欄內每天都有資料的縣市。回傳 (格子或 None, 缺幾個縣市)。"""
    have = [n for n in names if region_cell(data, [n], days) is not None]
    return (region_cell(data, have, days) if have else None), len(names) - len(have)


def columns(today):
    """明天、後天、大後天各一欄，第四、五天併一欄。"""
    d = [today + timedelta(days=i) for i in range(1, 6)]
    return [[d[0]], [d[1]], [d[2]], [d[3], d[4]]]


def headline(home_days, today):
    """回傳 (大標, 紅字)；沒有可寫的變化回 None。"""
    end = (today + timedelta(days=5)).isoformat()
    days = [x for x in home_days if today.isoformat() < x["date"] <= end
            and x.get("lo") is not None and x.get("hi") is not None]
    if not days:
        return None

    def when(x):
        d = date.fromisoformat(x["date"])
        return "明天" if d == today + timedelta(days=1) else "週" + WEEK[d.weekday()]

    def md(xs):
        first = date.fromisoformat(xs[0]["date"])
        return f"{first.month}/{first.day}" + "".join(f"、{date.fromisoformat(x['date']).day}" for x in xs[1:3])

    lo = min(x["lo"] for x in days)
    if lo <= 15:
        # 轉冷日取白天也涼（高溫 <20°）的那天；只有入夜降到 15° 的前一天不算
        first = next((x for x in days if x["lo"] <= 15 and x["hi"] < 20), None) or \
            next(x for x in days if x["lo"] <= 15)
        return f"{when(first)}起轉冷", f"竹東低溫 {round(lo)}°（{md([x for x in days if x['lo'] == lo])}）"
    for a, b in zip(days, days[1:]):
        if a["hi"] - b["hi"] >= 4:
            return f"{when(b)}起降溫", f"竹東高溫 {round(a['hi'])}° 降到 {round(b['hi'])}°"
    wet = [x for x in days if (x.get("pop") or 0) >= 60]
    if wet:
        return f"{when(wet[0])}起轉雨", f"竹東降雨機率 {round(wet[0]['pop'])}%（{md(wet[:1])}）"
    return "天氣有變化", f"竹東低溫 {round(lo)}°"


def column_note(prev_hi, cell):
    """欄位型態標籤（以竹苗為準）。cell: (低, 高, 天氣詞)。"""
    note = (["降溫"] if prev_hi is not None and prev_hi - cell[1] >= 4 else []) + (["有雨"] if "雨" in cell[2] else [])
    return "、".join(note) or ("早晚冷" if cell[0] <= 15 else cell[2])


def render_cold(path, data, home_days, today, stamp):
    """data: {縣市: {要素: [{t, ...}]}}（縣市一週預報）。成功回 True。"""
    try:
        cols = columns(today)
        keys = [[d.isoformat() for d in c] for c in cols]
        rows = [(name, [partial_cell(data, ns, k) for k in keys]) for name, ns in REGIONS]
        title = headline(home_days, today)
        home = [cell for cell, _ in dict(rows)[HOME_REGION]]
        if title is None or any(c is None for c in home):
            return False
        from PIL import Image, ImageDraw
        img = Image.new("RGB", (1080, 1420), BG)
        d = ImageDraw.Draw(img)

        def t(x, y, s, size, color=INK, anchor="mm", weight="Bold"):
            d.text((x, y), s, font=_font(size, weight), fill=color, anchor=anchor)

        t(540, 78, title[0], 96, BLUE)
        t(540, 178, title[1], 54, RED)
        xs = [254 + i * 199 for i in range(4)]
        prev_hi = None
        for x, col, cell in zip(xs, cols, home):
            label = f"{WEEK[col[0].weekday()]} {col[0].day}" if len(col) == 1 else \
                f"{WEEK[col[0].weekday()]}{WEEK[col[1].weekday()]} {col[0].day}–{col[1].day}"
            d.rounded_rectangle([x, 246, x + 188, 312], 30, fill=BLUE)
            t(x + 94, 278, label, 36 if len(col) == 1 else 30, "#FFFFFF")
            note = column_note(prev_hi, cell)
            t(x + 94, 340, note if len(col) == 1 else f"兩天合併・{note}", 28 if len(col) == 1 else 22, SUB)
            prev_hi = cell[1]
        y = 374
        for name, cells in rows:
            mine = name == HOME_REGION
            d.rounded_rectangle([24, y, 1056, y + 124], 22, fill=SEL if mine else CARD,
                                outline=BLUE if mine else LINE, width=3 if mine else 2)
            t(138, y + 62, name, 42)
            for x, (cell, missing) in zip(xs, cells):
                d.rounded_rectangle([x, y + 10, x + 188, y + 114], 18, fill=FILL[cell[2]] if cell else LINE)
                if cell:
                    t(x + 94, y + (58 if missing else 46), f"{cell[0]}–{cell[1]}°", 40 if missing else 48)
                    t(x + 94, y + (95 if missing else 90), cell[2], 22 if missing else 28, SUB)
                else:
                    t(x + 94, y + 46, "缺資料", 36, SUB)
                if missing:
                    # 有資料時放在溫度上方（溫度略縮小下移），整區缺時放在「缺資料」下方
                    t(x + 94, y + (25 if cell else 90), f"缺 {missing} 縣市", 20, RED)
            y += 136
        t(32, y + 22, "各區為區內縣市最低到最高（併欄取兩天）；低溫屬清晨那天；竹東為鄉鎮預報", 24, SUB, "lm", "Regular")
        t(32, y + 62, f"資料：中央氣象署一週預報・{stamp}", 26, SUB, "lm", "Regular")
        if any(missing for _, cells in rows for _, missing in cells):
            t(32, y + 100, "標「缺 N 縣市」的格子只用有資料的縣市計算", 24, RED, "lm", "Regular")
            y += 38
        img.crop((0, 0, 1080, y + 96)).save(path, "JPEG", quality=90)
        return True
    except Exception as e:
        print("低溫特報表失敗", type(e).__name__)
        return False
