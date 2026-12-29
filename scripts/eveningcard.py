#!/usr/bin/env python3
"""晚報圖卡（任務 20261226-02；20261228-01 改成依當天狀態呈現，判定在 verdict.py）。欄位由 evening.compose 填，和文字版同一次計算。
缺資料的欄位照寫「無資料／未確認」，不補值。"""
import re
from datetime import date

from morning import BG, BLUE, CARD, INK, LINE, SUB, font

W, M, P = 1080, 32, 36
RED, ORANGE, YELLOW, GRAY = "#C62828", "#B45309", "#8A6D00", "#55627D"


def lasting_lines(s):
    """低溫持續句拆行。已開始且看得到回溫的常見句型照預覽寫法；其他句型原文拆行，「至少」等但書不漏。"""
    m = re.fullmatch(r"竹東自 (.+?)起已約 (\d+) 小時在 (\d+°) 以下、預計到 (.+?)、整段約 (\d+) 小時", s or "")
    if m:
        start, hours, limit, until, total = m.groups()
        return [f"竹東 {limit} 以下自 {start}起已約 {hours} 小時", f"預計到 {until}，整段約 {total} 小時"]
    return [p for p in re.split("[，、]", (s or "").replace("（", "，（", 1)) if p]


def draw(d, stamp):
    """回傳 PIL 圖。缺 Pillow 或字型會丟例外，由呼叫端退回文字版。"""
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (W, 2600), BG)
    c = ImageDraw.Draw(img)

    def text(x, y, s, size, fill=INK, bold=True, anchor="la", width=None):
        weight = "Bold" if bold else "Regular"
        while width and size > 20 and c.textlength(s, font=font(size, weight)) > width:
            size -= 2
        c.text((x, y), s, font=font(size, weight), fill=fill, anchor=anchor)

    def box(y0, y1, fill=CARD, x0=M, x1=W - M):
        c.rounded_rectangle([x0, y0, x1, y1], 24, fill=fill, outline=LINE, width=2)

    full = W - 2 * M - 2 * P
    v = d["verdict"]

    def wrap(s, size, width, weight="Bold"):
        """依寬度換行；優先在「；」「，」後斷，放不下才逐字斷。"""
        out, line = [], ""
        for piece in re.findall(r"[^；，、]*[；，、]?", s):
            if line and c.textlength(line + piece, font=font(size, weight)) > width:
                out.append(line)
                line = ""
            for ch in piece:
                if c.textlength(line + ch, font=font(size, weight)) > width:
                    out.append(line)
                    line = ""
                line += ch
        return [x.rstrip("；") for x in out + [line] if x]

    day = date.fromisoformat(d["day"])
    text(M, 28, f"明天 {day.month}/{day.day}（{'一二三四五六日'[day.weekday()]}）竹東", 64)
    y = 118
    if d.get("note"):
        text(M, y, d["note"], 28, SUB, width=W - 2 * M)
        y += 42
    for part in wrap(v["head"], 54, W - 2 * M):
        text(M, y, part, 54)
        y += 70
    for part in wrap(v["basis"], 32, W - 2 * M, "Regular"):
        text(M, y, part, 32, SUB, False)
        y += 46
    y += 14

    a = d["alert"]
    if a["state"] == "active":                 # 大橫幅只給生效中的官方低溫特報
        fill = next((v for k, v in (("紅", RED), ("橙", ORANGE), ("黃", YELLOW)) if k in a["color"]), YELLOW)
        c.rounded_rectangle([M, y, W - M, y + 182], 24, fill=fill)
        text(W / 2, y + 16, f"低溫特報 {a['color']}", 62, "#FFFFFF", anchor="ma", width=full)
        text(W / 2, y + 108, f"{a['home'].split('（')[0]}・到 {a['until']}", 40, "#FFFFFF", anchor="ma", width=full)
        y += 198

    height = 390 if d.get("card_felt") else 310
    box(y, y + height)
    if d.get("temp"):
        text(W / 2, y + 4, d["temp"], 170, BLUE, anchor="ma", width=full)
        text(W / 2, y + 240, f"溫差 {d['diff']}", 40, SUB, anchor="ma")
    else:
        text(W / 2, y + 120, "氣溫：逐時資料不齊", 64, SUB, anchor="ma", width=full)
    if d.get("card_felt"):
        text(W / 2, y + 305, d["card_felt"], 46, RED if d.get("felt_red") else INK, anchor="ma", width=full)
    y += height + 16

    if v["rain"]:                              # 全天 ≤20% 壓成一行
        box(y, y + 100)
        text(W / 2, y + 50, v["rain"], 42, anchor="mm", width=full)
        y += 118
    else:
        box(y, y + 226)
        text(M + P, y + 16, "降雨機率", 36, SUB)
        if not d["pops"]:
            text(W / 2, y + 100, "無資料", 62, SUB, anchor="ma")
        for i, (name, pop) in enumerate(d["pops"]):
            x = M + (W - 2 * M) * (2 * i + 1) / 8
            text(x, y + 68, name, 40, anchor="ma")
            text(x, y + 120, pop, 62, BLUE, anchor="ma", width=(W - 2 * M) / 4 - 16)
        y += 244

    text(M + 8, y, f"之後兩天　{d['outlook']}{d.get('wnote', '')}", 36, SUB, width=W - 2 * M - 16)
    y += 56
    half = (W - 2 * M - 16) / 2
    for i, (label, temp, pop) in enumerate(d["next"]):
        x = M + i * (half + 16)
        box(y, y + 176, x0=x, x1=x + half)
        text(x + half / 2, y + 12, f"{label}　{pop.replace('雨', '雨 ')}", 38, anchor="ma")
        text(x + half / 2, y + 74, temp, 70, BLUE, anchor="ma", width=half - 24)

    y += 196
    text(M + 8, y, "六區　明天 6 時後・區內最低到最高", 36, SUB)
    text(W - M - 8, y, "雨＝最高機率", 30, SUB, False, "ra")
    y += 56
    regions = d["regions"]
    rows = max(1, len(regions))
    box(y, y + rows * 90)
    if not regions:
        text(W / 2, y + 45, "縣市預報抓不到", 46, SUB, anchor="mm")
    for i, r in enumerate(regions):
        yy = y + i * 90 + 45
        if i:
            c.line([M + 20, y + i * 90, W - M - 20, y + i * 90], fill=LINE, width=2)
        if r.get("short"):
            text(M + P, yy - 14, r["name"], 42, anchor="lm")
            text(M + P, yy + 28, r["short"], 24, SUB, False, "lm")
        else:
            text(M + P, yy, r["name"], 46, anchor="lm")
        if not r.get("temp"):
            text(470, yy, "無資料", 46, SUB, anchor="mm")
            continue
        text(470, yy, r["temp"], 52, BLUE, anchor="mm")
        text(660, yy, r["rain"], 40, SUB, anchor="mm", width=170)
        text(W - M - P, yy, r["word"], 46, anchor="rm", width=240)

    y += rows * 90 + 18
    # Liu 12/29 19:3x：沒有特報、冷空氣未達分級就不寫；「抓不到資料」不等於沒事，頁尾留灰字
    missing = ([] if a["state"] in ("active", "none") else ["低溫特報：這次抓不到資料，未確認"]) \
        + ([] if d.get("level") != "不定級" else ["冷空氣：沒有台北預報資料，不定級"])
    for line in missing:
        text(M + 8, y, line, 28, SUB, False, width=W - 2 * M - 16)
        y += 40
    text(M + 8, y, d["card_source"], 28, SUB, False, width=W - 2 * M - 16)
    text(M + 8, y + 40, stamp, 28, SUB, False)
    return img.crop((0, 0, W, y + 100))
