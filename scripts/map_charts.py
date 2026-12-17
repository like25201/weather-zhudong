#!/usr/bin/env python3
"""分段雨量地圖：近期版（逐 12 小時）與逐日版。版式見 STANDARD.md。

地圖只用氣象署定量降水預報原圖（逐 12 小時），不自繪、不相加推算單日總量。
有效時段沿用 composite.forecast_base 推算；沒有圖或沒有數值就明標。
"""
import os
from datetime import date, datetime, timedelta

import composite

BG, CARD, INK, SUB, LINE = "#F2F5FB", "#FFFFFF", "#142038", "#55627D", "#D9E1EF"
BLUE, TEAL, RED, SEL = "#1747A6", "#0891B2", "#C62828", "#E3ECFB"
WEEK = "一二三四五六日"
RATIO, CROP = 0.83, (0.295, 0.12, 0.90, 0.955)      # 同 morning.RAIN_CROP
BLANK = [(0.0, 0.11, 0.41, 0.45), (0.835, 0.45, 1.0, 0.945), (0.74, 0.935, 1.0, 0.975)]
SCALE = [("#C1C1C1", "0.5"), ("#99FFFF", "1"), ("#00CCFF", "2"), ("#0099FF", "5"), ("#0066FF", "10"),
         ("#339900", "15"), ("#33FF00", "20"), ("#FFFF00", "30"), ("#FFCC00", "40"),
         ("#FF9900", "50"), ("#FF0000", "70+")]


def _font(size, weight="Bold"):
    from warning_charts import _font as f
    return f(size, weight)


def slots(maps, outdir, now):
    """逐 12 小時原圖 → [(起始時刻, 檔案路徑)]，依時間排序。過期、缺檔、時間不明一律不用。"""
    out = {}
    for m in maps or []:
        hrs = composite.parse_hours(m.get("label"))
        base = composite.forecast_base(m.get("issued"), "12h") if m.get("group", "12h") == "12h" else None
        path = os.path.join(outdir, m.get("file") or "")
        if not hrs or base is None or hrs[1] - hrs[0] != 12 or not os.path.isfile(path):
            continue
        start = base + timedelta(hours=hrs[0])
        if start + timedelta(hours=12) > now:
            out[start] = path
    return sorted(out.items())


def _map(path, width):
    from PIL import Image, ImageDraw
    with Image.open(path) as src:
        img = src.convert("RGB")
    w, h = img.size
    if abs(w / h - RATIO) < 0.03:
        draw, fill = ImageDraw.Draw(img), img.getpixel((int(w * 0.04), int(h * 0.55)))
        for a, b, c, d in BLANK:
            draw.rectangle([w * a, h * b, w * c, h * d], fill=fill)
        img = img.crop((int(w * CROP[0]), int(h * CROP[1]), int(w * CROP[2]), int(h * CROP[3])))
    img.thumbnail((width, int(width * 1.66)), Image.LANCZOS)
    return img


def _canvas(height):
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (1080, height), BG)
    d = ImageDraw.Draw(img)

    def t(x, y, s, size, color=INK, anchor="la", weight="Bold"):
        d.text((x, y), s, font=_font(size, weight), fill=color, anchor=anchor)

    return img, d, t


def _legend(d, t, y, stamp):
    d.rounded_rectangle([24, y, 1056, y + 100], 20, fill=CARD, outline=LINE, width=2)
    t(44, y + 50, "雨量 mm", 28, INK, "lm")
    for i, (color, val) in enumerate(SCALE):
        x = 196 + i * 77
        d.rectangle([x, y + 16, x + 74, y + 52], fill=color)
        t(x + 37, y + 76, val, 24, INK, "mm")
    t(32, y + 120, f"溫度與降雨機率為竹東全日值・資料：中央氣象署・{stamp}", 24, SUB, weight="Regular")


def _values(day):
    if not day or day.get("lo") is None or day.get("hi") is None:
        temp = "無資料"
    else:
        temp = f"{round(day['lo'])}–{round(day['hi'])}°"
    pop = (day or {}).get("pop")
    return temp, pop


def _period(start):
    return ("白天", "08–20 時") if 6 <= start.hour < 18 else ("晚上", "20 時–隔天 08 時")


def render_near(path, maps, outdir, days, now, stamp):
    """近期版：最多四張逐 12 小時圖，兩欄排列。"""
    try:
        items = slots(maps, outdir, now)[:4]
        if not items:
            return False
        rows = (len(items) + 1) // 2
        img, d, t = _canvas(150 + rows * 778 + 175)
        by = {x["date"]: x for x in days}
        t(32, 24, "近期降雨・分段", 60)
        first, last = items[0][0], items[-1][0] + timedelta(hours=12)
        t(32, 108, f"{first:%m/%d %H:%M} → {last:%m/%d %H:%M}", 30, SUB)
        for i, (start, src) in enumerate(items):
            x, y = 24 + (i % 2) * 524, 164 + (i // 2) * 778
            name, hours = _period(start)
            d.rounded_rectangle([x, y, x + 508, y + 762], 24, fill=CARD, outline=LINE, width=2)
            d.rounded_rectangle([x + 20, y + 18, x + 232, y + 70], 26, fill=BLUE)
            t(x + 126, y + 44, f"{start:%m/%d} {name}", 30, "#FFFFFF", "mm")
            t(x + 488, y + 44, hours, 26, SUB, "rm")
            m = _map(src, 420)
            m.thumbnail((420, 568))
            img.paste(m, (x + 254 - m.width // 2, y + 86))
            # 晚上那張跨到隔天，溫度標隔天、寫明日期，不混日
            day = (start + timedelta(days=1 if name == "晚上" else 0)).date()
            temp, pop = _values(by.get(day.isoformat()))
            d.rounded_rectangle([x + 16, y + 668, x + 492, y + 746], 16, fill=SEL)
            t(x + 30, y + 707, f"竹東 {day:%m/%d}", 28, TEAL, "lm")
            t(x + 200, y + 707, temp, 44, INK, "lm")
            t(x + 478, y + 707, "雨 –" if pop is None else f"雨{round(pop)}%", 40,
              RED if (pop or 0) >= 60 else SUB, "rm")
        _legend(d, t, 164 + rows * 778, stamp)
        img.save(path, "JPEG", quality=90)
        return True
    except Exception as e:
        print("近期雨量圖失敗", type(e).__name__)
        return False


def render_daily(path, maps, outdir, days, now, stamp):
    """逐日版：今天起五天，一天一張卡；有原圖的日子放白天／晚上兩張。"""
    try:
        today = now.date().isoformat()
        days = [x for x in days if x["date"] >= today][:5]
        items = slots(maps, outdir, now)
        if not days or not items:
            return False
        by = {}
        for start, src in items:
            by.setdefault(start.date().isoformat(), {})[_period(start)[0]] = src
        heights = [670 if x["date"] in by else 190 for x in days]
        img, d, t = _canvas(164 + sum(heights) + 18 * len(days) + 175)
        t(32, 24, "逐日天氣・竹東", 60)
        t(32, 108, f"{int(days[0]['date'][5:7])}/{int(days[0]['date'][8:])} 起 {len(days)} 天", 32, SUB)
        y = 164
        for day, h in zip(days, heights):
            dt = date.fromisoformat(day["date"])
            temp, pop = _values(day)
            d.rounded_rectangle([24, y, 1056, y + h], 24, fill=CARD, outline=LINE, width=2)
            d.rounded_rectangle([44, y + 22, 236, y + 168], 20, fill=SEL)
            t(140, y + 70, f"{dt:%m/%d}", 50, BLUE, "mm")
            t(140, y + 132, "週" + WEEK[dt.weekday()], 34, SUB, "mm")
            t(266, y + 68, temp, 64, INK, "lm")
            t(1030, y + 68, "雨 –" if pop is None else f"雨 {round(pop)}%", 54,
              RED if (pop or 0) >= 60 else SUB, "rm")
            wx = day.get("wx") or []
            t(266, y + 136, (wx[0] if wx else "天氣無資料")[:14], 36, INK, "lm")
            if day["date"] not in by:
                t(1030, y + 136, "無雨量圖" if pop is not None else "無雨量圖、無降雨機率", 28, SUB, "rm")
            else:
                for k, (name, label) in enumerate((("白天", "白天 08–20 時"), ("晚上", "晚上 20 時–隔天 08 時"))):
                    cx = 290 + k * 500
                    t(cx, y + 200, label, 30, TEAL, "mm")
                    src = by[day["date"]].get(name)
                    if src:
                        m = _map(src, 255)
                        img.paste(m, (cx - m.width // 2, y + 228))
                    else:
                        t(cx, y + 440, "無雨量圖", 30, SUB, "mm")
            y += h + 18
        _legend(d, t, y, stamp)
        img.save(path, "JPEG", quality=90)
        return True
    except Exception as e:
        print("逐日雨量圖失敗", type(e).__name__)
        return False
