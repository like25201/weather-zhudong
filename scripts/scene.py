#!/usr/bin/env python3
"""早報左上「天氣示意」：本站自繪台灣輪廓與五區今日最高降雨機率（縣市預報），取代氣象署地面天氣圖原圖。
氣壓、風向、鋒面等氣象術語不上圖（Liu 2026-12-24）。"""
import json, math, os

W, H = 680, 740             # 佔滿左欄（概況行 2026-12-24 拿掉）
SAFE_BOTTOM = H - 94             # 地圖比例用
SEA, LAND, COAST, INK, SUB = "#DCE7F0", "#F7F4EA", "#8A9BAA", "#142038", "#55627D"
# 降雨機率牌底色：(下限, 底, 字)
BADGE = ((60, "#1747A6", "#FFFFFF"), (30, "#9CC8F0", INK), (0, "#FFFFFF", INK))
LAT, LON = (21.86, 25.33), (119.95, 122.05)     # 本島＋鄰近離島；澎湖以西不畫
SCALE = (SAFE_BOTTOM - 22) / (LAT[1] - LAT[0])  # px / 緯度 1°
KX = math.cos(math.radians(23.7))
OX, OY = W / 2 - (LON[1] - LON[0]) * KX * SCALE / 2, 50
# 區名 → (牌左上角, 台灣上的指示點 (經, 緯))
SPOTS = {"竹、苗": ((24, 180), (120.95, 24.6)),
         "中～屏": ((24, 320), (120.45, 23.3)),
         "北、桃": ((492, 170), (121.35, 24.98)),
         "基、宜": ((492, 280), (121.72, 24.7)),
         "花、東": ((492, 408), (121.35, 23.45))}
BW, BH = 164, 80
RINGS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tw_counties.json")


def xy(lon, lat):
    return OX + (lon - LON[0]) * KX * SCALE, OY + (LAT[1] - lat) * SCALE


def rings(path=RINGS_PATH):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)["rings"]
    return [r for r in data if all(LON[0] <= p[0] <= LON[1] and LAT[0] <= p[1] <= LAT[1] for p in r)]


def peak_pop(reg):
    pops = [p for p in reg.get("pops", []) if p is not None]
    return max(pops) if pops else None


def facts(regs):
    """示意圖只畫五區今日最高降雨機率；氣壓、風向、鋒面不上圖（Liu 2026-12-24）。"""
    return {"pops": {r["name"]: peak_pop(r) for r in regs}}


def draw(img, origin, f, font):
    """把示意圖畫在 img 的 origin 起、W×H 的範圍。font(size, weight) 由呼叫端給。回傳畫了哪些元素。"""
    from PIL import Image, ImageDraw
    layer = Image.new("RGB", (W, H), SEA)
    d = ImageDraw.Draw(layer)
    drawn = ["outline"]
    for r in rings():
        d.polygon([xy(*p) for p in r], fill=LAND, outline=COAST)

    for name, (pos, at) in SPOTS.items():
        if name not in f["pops"]:
            continue
        pop = f["pops"][name]
        x, y = pos
        ax, ay = xy(*at)
        d.line([x + BW if x < W / 2 else x, y + BH / 2, ax, ay], fill=COAST, width=2)
        d.ellipse([ax - 5, ay - 5, ax + 5, ay + 5], fill=INK)
        fill, ink = next((c, t) for lo, c, t in BADGE if pop is None or pop >= lo)
        if pop is None:
            fill, ink = "#FFFFFF", INK
        home = name == "竹、苗"                       # 竹東所在區加紅框
        d.rounded_rectangle([x, y, x + BW, y + BH], 14, fill=fill, outline="#C62828" if home else COAST, width=5 if home else 2)
        d.text((x + BW / 2, y + 22), name, font=font(26, "Bold"), fill=ink, anchor="mm")
        d.text((x + BW / 2, y + 56), "雨 無資料" if pop is None else f"雨 {pop}%", font=font(32, "Bold"), fill=ink, anchor="mm")
    if f["pops"]:
        drawn.append("pops")

    d.text((W - 12, H - 12), "本站自繪示意・%＝今日各區最高降雨機率", font=font(17, "Regular"), fill=SUB, anchor="rs")
    img.paste(layer, origin)
    return drawn
