#!/usr/bin/env python3
"""早報左上「天氣示意」：本站用站內資料自繪，取代氣象署地面天氣圖原圖。

只畫有資料的元素：各區今日最高降雨機率（縣市預報）、實測東北風箭頭與氣壓（測站觀測）、
迎風面雨線（東北風成立且北桃降雨機率達 30%）、「預報提及鋒面」字牌（預報文字）。
高低壓中心與鋒面線沒有座標資料，不畫、不猜位置（瓜瓜 2026-12-24 裁決）。"""
import json, math, os

import synoptic

W, H = 680, 740             # 佔滿左欄（概況行 2026-12-24 拿掉）
# 判讀面板（最多三行）蓋在底部 124px；示意圖元素一律畫在這條線以上
SAFE_BOTTOM = H - 124
SEA, LAND, COAST, INK, SUB = "#DCE7F0", "#F7F4EA", "#8A9BAA", "#142038", "#55627D"
ARROW, RAIN = "#0F766E", "#1F6FD1"
# 降雨機率牌底色：(下限, 底, 字)
BADGE = ((60, "#1747A6", "#FFFFFF"), (30, "#9CC8F0", INK), (0, "#FFFFFF", INK))
WINDWARD_POP = 30
LAT, LON = (21.86, 25.33), (119.95, 122.05)     # 本島＋鄰近離島；澎湖以西不畫
SCALE = (SAFE_BOTTOM - 22) / (LAT[1] - LAT[0])  # px / 緯度 1°
KX = math.cos(math.radians(23.7))
OX, OY = W / 2 - (LON[1] - LON[0]) * KX * SCALE / 2, 10
# 區名 → (牌左上角, 台灣上的指示點 (經, 緯))
SPOTS = {"竹、苗": ((24, 180), (120.95, 24.6)),
         "中～嘉": ((24, 300), (120.55, 23.8)),
         "南高屏": ((24, 420), (120.45, 22.8)),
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


def facts(regs, stations, obs_time, overview, now):
    """要畫哪些元素。沒有資料支持的一律是 None／False。"""
    fresh = bool(stations) and obs_time is not None and now - obs_time <= synoptic.STALE
    mon = synoptic.monsoon(stations) if fresh else None
    # 平均風向落在東北象限才畫「東北風」箭頭
    ne = mon if mon and 10 <= mon[2] <= 80 else None
    north = next((peak_pop(r) for r in regs if r["name"].startswith("北")), None)
    return {"wind": ne,
            "pressure": synoptic.high_pressure(stations) if fresh else None,
            "windward": bool(ne and north is not None and north >= WINDWARD_POP),
            "front": "鋒面" in (overview or ""),
            "pops": {r["name"]: peak_pop(r) for r in regs}}


def draw(img, origin, f, font):
    """把示意圖畫在 img 的 origin 起、W×H 的範圍。font(size, weight) 由呼叫端給。回傳畫了哪些元素。"""
    from PIL import Image, ImageDraw
    layer = Image.new("RGB", (W, H), SEA)
    d = ImageDraw.Draw(layer)
    drawn = ["outline"]
    for r in rings():
        d.polygon([xy(*p) for p in r], fill=LAND, outline=COAST)

    if f["windward"]:                       # 迎風面雨線：北部與東北角外海到近岸
        for lon, lat in ((121.35, 25.22), (121.62, 25.3), (121.9, 25.18), (121.98, 24.9), (121.98, 24.62), (121.5, 25.05), (121.72, 24.82)):
            x, y = xy(lon, lat)
            for dx in (0, 14):
                d.line([x + dx + 6, y - 8, x + dx - 4, y + 16], fill=RAIN, width=4)
        drawn.append("rain")

    if f["wind"]:
        x0, y0, x1, y1 = 620, 32, 524, 102          # 由東北吹向西南
        d.line([x0, y0, x1, y1], fill=ARROW, width=18)
        ang = math.atan2(y1 - y0, x1 - x0)
        tip = (x1 + math.cos(ang) * 30, y1 + math.sin(ang) * 30)
        side = [(x1 + math.cos(ang + s) * 30, y1 + math.sin(ang + s) * 30) for s in (math.pi / 2, -math.pi / 2)]
        d.polygon([tip, *side], fill=ARROW)
        d.text((664, 112), "東北風", font=font(36, "Bold"), fill=ARROW, anchor="rm")
        d.text((664, 142), f"{f['wind'][0]} 站實測", font=font(22, "Regular"), fill=SUB, anchor="rm")
        drawn.append("wind")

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

    if f["pressure"] is not None and f.get("quiet_pressure"):      # 寒流時氣壓退第二層：小灰字
        d.text((16, 108), f"氣壓 {f['pressure']:.0f} hPa", font=font(20, "Regular"), fill=SUB, anchor="lm")
        drawn.append("pressure")
    elif f["pressure"] is not None:
        d.rounded_rectangle([14, 78, 244, 138], 14, fill="#FFFFFF", outline=COAST, width=2)
        d.text((129, 108), f"氣壓 {f['pressure']:.0f} hPa", font=font(30, "Bold"), fill=INK, anchor="mm")
        drawn.append("pressure")

    if f["front"]:
        d.rounded_rectangle([14, 530, 236, 584], 14, fill="#FFF1EE", outline="#D8553F", width=3)
        d.text((125, 557), "預報提及鋒面", font=font(28, "Bold"), fill="#B23B2E", anchor="mm")
        drawn.append("front")

    d.text((W - 12, SAFE_BOTTOM - 8), "本站自繪示意・%＝今日各區最高降雨機率", font=font(17, "Regular"), fill=SUB, anchor="rs")
    img.paste(layer, origin)
    return drawn
