#!/usr/bin/env python3
"""任務 20261231-01：低溫週卡逐日版預覽。只產圖，不推播、不部署，不改正式版的 warning_charts。
用法: week_daily_preview.py fetch  <輸出目錄>   （需 CWA_API_KEY；存 data.json）
      week_daily_preview.py render <輸出目錄>   （讀 data.json 產現行版、逐日版、並排對照與核對表）"""
import json, os, sys
from datetime import date, datetime, timedelta

import fetch
import insights
import morning
import warning_charts as wc

DAYS = 5


def pull(outdir):
    key = os.environ["CWA_API_KEY"].strip()
    now = datetime.now(fetch.TPE)
    data = {"now": now.isoformat(timespec="seconds"),
            "counties": morning.counties(fetch.get("F-D0047-091", key)),
            "home": fetch.town_forecast(fetch.get("F-D0047-011", key, {"LocationName": fetch.TOWN}))}
    with open(os.path.join(outdir, "data.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))


def low_only(data, names, day):
    """只有清晨低溫（高溫或天氣還沒報到）的格子 → (低溫或 None, 缺幾個縣市)。"""
    lows = []
    for n in names:
        v = [float(r["MinTemperature"]) for r in data.get(n, {}).get("最低溫度", [])
             if insights.low_date(r) == day and r.get("MinTemperature") not in (None, "")]
        if v:
            lows.append(min(v))
    return (int(min(lows) + 0.5) if lows else None), len(names) - len(lows)


def day_columns(data, today):
    """明天起最多 5 天（Liu 2026-12-31：7 天太壓迫）；尾端完全沒資料的日子不開欄，中間缺的留欄標缺。"""
    days = [today + timedelta(days=i) for i in range(1, DAYS + 1)]
    while days and all(low_only(data, ns, days[-1].isoformat())[0] is None
                       and wc.partial_cell(data, ns, [days[-1].isoformat()])[0] is None for _, ns in wc.REGIONS):
        days.pop()
    return days


def render_daily(path, data, home_days, today, stamp):
    from PIL import Image, ImageDraw
    cols = day_columns(data, today)
    title = wc.headline(home_days, today)
    if not cols or title is None:
        return False
    rows = [(name, [wc.partial_cell(data, ns, [d.isoformat()]) for d in cols]) for name, ns in wc.REGIONS]
    img = Image.new("RGB", (1080, 1800), wc.BG)
    d = ImageDraw.Draw(img)

    def t(x, y, s, size, color=wc.INK, anchor="mm", weight="Bold"):
        d.text((x, y), s, font=wc._font(size, weight), fill=color, anchor=anchor)

    t(540, 78, title[0], 96, wc.BLUE)
    t(540, 178, title[1], 54, wc.RED)
    left, right, gap = 146, 1064, 6
    w = (right - left - gap * (len(cols) - 1)) // len(cols)
    xs = [left + i * (w + gap) for i in range(len(cols))]
    prev_hi = None
    for x, day, (cell, _) in zip(xs, cols, dict(rows)[wc.HOME_REGION]):
        c = x + w // 2
        d.rounded_rectangle([x, 236, x + w, 340], 24, fill=wc.BLUE)
        t(c, 266, "週" + wc.WEEK[day.weekday()], 30, "#FFFFFF")
        t(c, 312, f"{day.month}/{day.day}", 38, "#FFFFFF")
        if cell:
            for j, word in enumerate(wc.column_note(prev_hi, cell).split("、")):
                t(c, 370 + j * 34, word, 28, wc.SUB)
        elif low_only(data, dict(wc.REGIONS)[wc.HOME_REGION], day.isoformat())[0] is not None:
            t(c, 370, "僅清晨", 28, wc.SUB)
        prev_hi = cell[1] if cell else None                    # 缺天不跨天比降溫
    y = 432
    for name, cells in rows:
        mine = name == wc.HOME_REGION
        d.rounded_rectangle([14, y, 1070, y + 176], 22, fill=wc.SEL if mine else wc.CARD,
                            outline=wc.BLUE if mine else wc.LINE, width=3 if mine else 2)
        t(78, y + 88, name, 36)
        for x, day, (cell, missing) in zip(xs, cols, cells):
            c = x + w // 2
            d.rounded_rectangle([x, y + 8, x + w, y + 168], 18, fill=wc.FILL[cell[2]] if cell else wc.LINE)
            if cell:
                t(c, y + 44, f"{cell[1]}°", 54)
                t(c, y + 101, f"{cell[0]}°", 54, wc.BLUE)
                t(c, y + 147, f"缺{missing}縣市" if missing else cell[2], 26, wc.RED if missing else wc.SUB)
                continue
            lo, gone = low_only(data, dict(wc.REGIONS)[name], day.isoformat())
            if lo is None:
                t(c, y + 88, "缺資料", 30, wc.SUB)
            else:
                t(c, y + 44, "高缺", 30, wc.SUB)
                t(c, y + 101, f"{lo}°", 54, wc.BLUE)
                if gone:
                    t(c, y + 147, f"缺{gone}縣市", 26, wc.RED)
        y += 188
    lines = ["每格上面＝最高溫、下面（藍字）＝最低溫；底色黃晴、灰陰、藍雨",
             "區內縣市最低到最高；低溫屬清晨那天；大標看竹東未來 5 天",
             f"資料：中央氣象署一週預報・{stamp}"]
    if any(c is None for _, cells in rows for c, _ in cells):
        lines.insert(2, "「高缺」＝預報只報到當天清晨，還沒有高溫與天氣")
    if len(cols) < DAYS:
        lines.insert(2, f"預報目前只到 {cols[-1].month}/{cols[-1].day}，之後不顯示")
    for i, s in enumerate(lines):
        t(24, y + 24 + i * 40, s, 28, wc.SUB, "lm", "Regular")
    img.crop((0, 0, 1080, y + 24 + len(lines) * 40)).save(path, "JPEG", quality=90)
    return True


def side_by_side(path, left, right):
    from PIL import Image, ImageDraw
    with Image.open(left) as a, Image.open(right) as b:
        out = Image.new("RGB", (a.width + b.width + 40, max(a.height, b.height) + 90), "#8A93A8")
        out.paste(a.convert("RGB"), (0, 90))
        out.paste(b.convert("RGB"), (a.width + 40, 90))
        d = ImageDraw.Draw(out)
        for x, s in ((a.width // 2, "現行版"), (a.width + 40 + b.width // 2, "逐日版（預覽）")):
            d.text((x, 45), s, font=wc._font(52), fill="#FFFFFF", anchor="mm")
    out.save(path, "JPEG", quality=90)


def report(data, today):
    """各區逐日值與各縣市原值（公開預報），供核對。"""
    lines = []
    for name, ns in wc.REGIONS:
        for i in range(1, DAYS + 1):
            day = (today + timedelta(days=i)).isoformat()
            cell, missing = wc.partial_cell(data, ns, [day])
            per = "　".join(f"{n} {g[0]:g}/{g[1]:g}" if g else f"{n} 缺"
                           for n in ns for g in [wc.county_day(data.get(n, {}), day)])
            tail = "" if cell else f"　僅清晨低溫 {low_only(data, ns, day)[0]}"
            lines.append(f"{name} {day[5:]}：{cell}　缺{missing}{tail}｜{per}")
    return "\n".join(lines) + "\n"


def render(outdir):
    with open(os.path.join(outdir, "data.json"), encoding="utf-8") as f:
        raw = json.load(f)
    now = datetime.fromisoformat(raw["now"])
    today, stamp = now.date(), f"{now:%m/%d %H:%M} 產圖"
    data, home = raw["counties"], insights.daily_series(raw["home"])
    cur, new = os.path.join(outdir, "week-card-current.jpg"), os.path.join(outdir, "week-card-daily.jpg")
    if not (wc.render_cold(cur, data, home, today, stamp) and render_daily(new, data, home, today, stamp)):
        raise SystemExit("產圖失敗：資料不足")
    side_by_side(os.path.join(outdir, "week-card-compare.jpg"), cur, new)
    with open(os.path.join(outdir, "values.txt"), "w", encoding="utf-8") as f:
        f.write(f"資料抓取 {raw['now']}\n" + report(data, today))
    print(report(data, today))


if __name__ == "__main__":
    {"fetch": pull, "render": render}[sys.argv[1]](sys.argv[2])
