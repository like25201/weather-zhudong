#!/usr/bin/env python3
"""晚報圖預覽（任務 20261226-02，未接上正式流程）。讀晚報文字版畫圖，數字只從文字取，不另外計算。
用法（在 repo 根目錄）: python3 docs/preview/20261226/make_evening_card.py <晚報文字檔> <輸出.jpg>"""
import os, re, sys
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "scripts"))
from PIL import Image, ImageDraw
from morning import BG, BLUE, CARD, INK, LINE, SUB, font

W, M, P = 1080, 32, 36
RED, ORANGE = "#C62828", "#B45309"


def parse(text):
    def get(pattern):
        m = re.search(pattern, text, re.M)
        if not m:
            raise ValueError("晚報文字格式不符：" + pattern)     # 正式版：任何缺漏就退回文字版
        return m.groups()
    d = {}
    d["month"], d["day"] = map(int, get(r"明天 (\d+)/(\d+) 竹東"))
    d["temp"], d["diff"], d["felt"] = get(r"^氣溫 (\S+?°)，溫差 (\S+?°)，(.+?)（模式估算）")
    d["pops"] = re.findall(r"(清晨|上午|下午|晚上) (\d+%)", get(r"^降雨機率：(.+)$")[0])
    d["taipei"], d["level"] = get(r"^冷空氣：台北低溫 (\S+?°)，(.+)$")
    d["so_far"], d["limit"], d["until"], d["total"] = get(r"^低溫持續：竹東已連續約 (\d+) 小時在 (\S+?°) 以下，預計到 (.+?)、整段約 (\d+) 小時")
    d["next"] = re.findall(r"(\d+/\d+) (\S+?°) 雨(\d+%)", get(r"^之後兩天：(.+)$")[0])
    d["trend"] = get(r"^之後兩天：.+；(.+)$")[0]
    d["color"], d["home"], d["expires"] = get(r"^低溫特報：最高(..)燈號，(.+?)（.+?），到 (.+)$")
    d["regions"] = re.findall(r"^(北、桃|竹、苗|中～屏|基、宜|花、東)：(\S+?°)，雨最高 (\d+%)，(.+)$", text, re.M)
    if len(d["pops"]) != 4 or len(d["next"]) != 2 or len(d["regions"]) != 5:
        raise ValueError("晚報文字欄位數不符")
    return d


def draw(d, stamp):
    img = Image.new("RGB", (W, 2400), BG)
    c = ImageDraw.Draw(img)
    text = lambda x, y, s, size, fill=INK, bold=True, anchor="la": c.text(
        (x, y), s, font=font(size, "Bold" if bold else "Regular"), fill=fill, anchor=anchor)
    box = lambda y0, y1, fill=CARD, x0=M, x1=W - M: c.rounded_rectangle([x0, y0, x1, y1], 24, fill=fill, outline=LINE, width=2)
    week = "一二三四五六日"[date(2026, d["month"], d["day"]).weekday()]
    text(M, 28, f"明天 {d['month']}/{d['day']}（{week}）竹東", 64)

    y = 130
    box(y, y + 390)
    text(W / 2, y + 4, d["temp"], 170, BLUE, anchor="ma")
    text(W / 2, y + 240, f"溫差 {d['diff']}", 40, SUB, anchor="ma")
    text(W / 2, y + 305, f"{d['felt']}（模式估算）", 46, RED, anchor="ma")

    y += 406
    c.rounded_rectangle([M, y, W - M, y + 182], 24, fill={"橙色": ORANGE, "紅色": RED}.get(d["color"], "#8A6D00"))
    text(W / 2, y + 16, f"低溫特報 {d['color']}燈號", 62, "#FFFFFF", anchor="ma")
    text(W / 2, y + 108, f"{d['home']}・到 {d['expires']}", 40, "#FFFFFF", anchor="ma")

    y += 198
    box(y, y + 236)
    word = d["level"].replace("預報達", "")
    text(M + P, y + 20, f"冷空氣　{word}", 54, RED)
    text(W - M - P, y + 36, f"預報・台北低溫 {d['taipei']}", 34, SUB, False, "ra")
    text(M + P, y + 100, f"竹東 {d['limit']} 以下已約 {d['so_far']} 小時", 40)
    text(M + P, y + 154, f"預計到 {d['until']}，整段約 {d['total']} 小時", 40)

    y += 252
    box(y, y + 226)
    text(M + P, y + 16, "降雨機率", 36, SUB)
    for i, (name, pop) in enumerate(d["pops"]):
        x = M + (W - 2 * M) * (2 * i + 1) / 8
        text(x, y + 68, name, 40, anchor="ma")
        text(x, y + 120, pop, 62, BLUE, anchor="ma")

    y += 244
    text(M + 8, y, f"之後兩天　{d['trend']}", 36, SUB)
    y += 56
    half = (W - 2 * M - 16) / 2
    for i, (day, temp, pop) in enumerate(d["next"]):
        x = M + i * (half + 16)
        box(y, y + 176, x0=x, x1=x + half)
        text(x + half / 2, y + 12, f"{day}　雨 {pop}", 38, anchor="ma")
        text(x + half / 2, y + 74, temp, 70, BLUE, anchor="ma")

    y += 196
    text(M + 8, y, "五區　明天 6 時後・縣市平均", 36, SUB)
    text(W - M - 8, y, "雨＝最高機率", 30, SUB, False, "ra")
    y += 56
    box(y, y + 5 * 90)
    for i, (name, temp, pop, feel) in enumerate(d["regions"]):
        yy = y + i * 90 + 45
        if i:
            c.line([M + 20, y + i * 90, W - M - 20, y + i * 90], fill=LINE, width=2)
        text(M + P, yy, name, 46, anchor="lm")
        text(470, yy, temp, 52, BLUE, anchor="mm")
        text(660, yy, f"雨{pop}", 40, SUB, anchor="mm")
        text(W - M - P, yy, feel, 46, anchor="rm")

    y += 5 * 90 + 18
    text(M + 8, y, "資料：中央氣象署；體感：Open-Meteo 模式（CC BY 4.0）", 28, SUB, False)
    text(M + 8, y + 40, stamp, 28, SUB, False)
    return img.crop((0, 0, W, y + 100))


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8") as f:
        src = f.read()
    stamp = sys.argv[3] if len(sys.argv) > 3 else "產圖：預覽"
    draw(parse(src), stamp).save(sys.argv[2], quality=92)
