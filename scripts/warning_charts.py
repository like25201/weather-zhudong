#!/usr/bin/env python3
"""預警圖（修正包8）：曲線版，達提前預警門檻才產圖推播。

繪圖標準見 repo 根目錄 STANDARD.md，改版式先改標準再改程式。
資料口徑：竹東鄉鎮一週預報（七日）＋五區縣市預報（約四日）；
涵蓋外明標無資料，不編造。降雨色塊為機率分級，非雨量。
"""
import math
from datetime import date

BG, CARD, INK, SUB, LINE = "#F2F5FB", "#FFFFFF", "#142038", "#55627D", "#D9E1EF"
BLUE, TEAL, RED, GREEN = "#1747A6", "#0891B2", "#C62828", "#1B5E20"
WEEK = "一二三四五六日"
# 降雨機率分級色階（STANDARD.md）：(上限, 顏色, 標籤)
def _font(size, weight="Bold"):
    from PIL import ImageFont
    for path, idx in ((f"/usr/share/fonts/opentype/noto/NotoSansCJK-{weight}.ttc", 3),
                      (f"/usr/share/fonts/truetype/noto/NotoSansCJK-{weight}.ttc", 0)):
        try:
            return ImageFont.truetype(path, size, index=idx)
        except Exception:
            continue
    raise OSError("找不到 Noto Sans CJK 字型")


def _label(d):
    dt = date.fromisoformat(d)
    return f"{dt.month}/{dt.day}", WEEK[dt.weekday()]


def _mean(vals):
    vals = [v for v in vals if v is not None]
    return sum(vals) / len(vals) if vals else None


def _series(region_days, home):
    """三條區域曲線：北部・宜蘭／中部／南部・花東，逐日 (lo,hi)。

    縣市資料涵蓋外（約第 5 天起）以竹東同日變化量延伸，圖上註明。
    """
    rd = {name: {x["date"]: x for x in days} for name, days in region_days}
    groups = [("北部・宜蘭", RED, ["北、桃", "基、宜"]),
              ("中部", "#FFFFFF", ["中～屏"]),
              ("南部・花東", GREEN, ["中～屏", "花、東"])]
    out = []
    for name, color, keys in groups:
        pts = []
        for i, h in enumerate(home):
            lo = _mean([rd.get(k, {}).get(h["date"], {}).get("lo") for k in keys])
            hi = _mean([rd.get(k, {}).get(h["date"], {}).get("hi") for k in keys])
            if (lo is None or hi is None) and pts and None not in pts[-1]:
                plo, phi = pts[-1]
                hlo = home[i].get("lo"); hhi = home[i].get("hi")
                phlo = home[i - 1].get("lo"); phhi = home[i - 1].get("hi")
                if None not in (hlo, hhi, phlo, phhi):
                    lo = min(max(plo + hlo - phlo, hlo - 2), hlo + 8)
                    hi = min(max(phi + hhi - phhi, hhi - 2), hhi + 6)
            pts.append((lo, hi))
        out.append((name, color, pts))
    return out


def render_curve(path, home, region_days, stamp):
    """曲線版 1080×1500：三區波形＋濕轉乾＋驟降標籤＋星期列。"""
    try:
        from PIL import Image, ImageDraw
        home = [d for d in home if d.get("lo") is not None and d.get("hi") is not None][:7]
        if len(home) < 4:
            return False
        img = Image.new("RGB", (1080, 1500), BG)
        d = ImageDraw.Draw(img)

        def txt(x, y, s, size, color=INK, anchor="la", weight="Bold"):
            d.text((x, y), s, font=_font(size, weight), fill=color, anchor=anchor)

        d.rounded_rectangle([24, 24, 1056, 1476], 36, fill=CARD, outline=LINE, width=2)
        lo_min = min(x["lo"] for x in home[1:]) if len(home) > 1 else home[0]["lo"]
        wet = next((x for x in home if (x.get("pop") or 0) >= 60), None)
        drop = max((home[i - 1]["hi"] - home[i]["hi"], i) for i in range(1, len(home)))
        title = "冷空氣南下" if lo_min <= 15 else "天氣明顯變化"
        txt(56, 52, f"未來一週{title}", 76, RED)
        txt(56, 140, f"竹東低溫探 {round(lo_min)}°", 64)
        txt(1024, 64, "天氣\n預警", 40, BLUE, "ra")
        sub = []
        if wet:
            sub.append(f"{_label(wet['date'])[0]} 降雨機率 {round(wet['pop'])}%")
        if drop[0] >= 4:
            sub.append(f"{_label(home[drop[1]]['date'])[0]} 高溫降約 {round(drop[0])}°")
        txt(56, 228, " → ".join(sub) or "留意溫度與降雨變化", 38, SUB)
        series = _series(region_days, home)
        x = 56
        for name, color, _ in series:
            d.line([x, 292, x + 52, 292], fill="#96A0B4" if color == "#FFFFFF" else color, width=10)
            txt(x + 64, 272, name, 36)
            x += 64 + int(d.textlength(name, font=_font(36))) + 44
        cx0, cy0, cx1, cy1 = 130, 340, 1024, 1010
        d.rounded_rectangle([cx0, cy0, cx1, cy1], 18, fill="#AED5F2")
        n = len(home)
        dayw = (cx1 - cx0) / n
        for i, day in enumerate(home):  # 週末粉紅底
            if date.fromisoformat(day["date"]).weekday() >= 5:
                d.rectangle([cx0 + dayw * i, cy0, cx0 + dayw * (i + 1), cy1], fill="#FADCDC")

        temps = [v for _, _, data in series for pair in data for v in pair if v is not None]
        ymin, ymax = min(temps) - 9, max(temps) + 7   # 下方放標籤、上方放濕乾圓標

        def Y(t):
            return cy1 - (t - ymin) / (ymax - ymin) * (cy1 - cy0)

        for t in range(int(ymin // 5 + 1) * 5, int(ymax) + 1, 5):
            d.line([cx0, Y(t), cx1, Y(t)], fill="#FFFFFF", width=2)
            txt(cx0 - 16, Y(t), f"{t}°", 34, SUB, "rm")

        def smooth(pts):
            out, ext = [], [pts[0]] + pts + [pts[-1]]
            for i in range(len(ext) - 3):
                p0, p1, p2, p3 = ext[i:i + 4]
                for j in range(24):
                    t = j / 24; t2, t3 = t * t, t * t * t
                    out.append(tuple(0.5 * ((2 * p1[k]) + (-p0[k] + p2[k]) * t
                                            + (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * t2
                                            + (-p0[k] + 3 * p1[k] - 3 * p2[k] + p3[k]) * t3)
                                     for k in range(2)))
            out.append(pts[-1])
            return out

        for name, color, data in series:
            pts = []
            for i, (lo, hi) in enumerate(data[:n]):
                if lo is None or hi is None:
                    continue
                pts += [(cx0 + dayw * (i + 0.25), Y(lo)), (cx0 + dayw * (i + 0.62), Y(hi))]
            if len(pts) < 4:
                continue
            sp = smooth(pts)
            if color == "#FFFFFF":
                d.line(sp, fill="#7887A0", width=15, joint="curve")
            d.line(sp, fill=color, width=9, joint="curve")
        if wet:  # 濕圓標；雨段結束後那天確定 <60% 才畫 →乾
            wi = home.index(wet)
            after = next((x for x in home[wi:] if x.get("pop") is None or x["pop"] < 60), None)
            turns_dry = bool(after) and after.get("pop") is not None
            bx = min(cx0 + dayw * wi + 10, 700)
            marks = [(0, "濕", BLUE)] + ([(200, "乾", "#962828")] if turns_dry else [])
            for dx, lab, bg in marks:
                d.ellipse([bx + dx, 380, bx + dx + 92, 472], fill=bg)
                txt(bx + dx + 46, 426, lab, 52, "#FFFFFF", "mm")
            if turns_dry:
                d.line([bx + 102, 426, bx + 188, 426], fill=INK, width=7)
                d.polygon([(bx + 188, 426), (bx + 164, 412), (bx + 164, 440)], fill=INK)
            txt(bx + 46, 486, f"雨 {round(wet['pop'])}%", 34, BLUE, "ma")
        if drop[0] >= 4:
            bx = max(160, min(cx0 + dayw * drop[1] - 170, 640))
            d.rounded_rectangle([bx, 850, bx + 340, 920], 14, fill="#781414")
            txt(bx + 170, 885, f"氣溫驟降 {round(drop[0])}°", 44, "#FFFFFF", "mm")
        mi = min(range(n), key=lambda i: home[i]["lo"])
        low = f"竹東 {_label(home[mi]['date'])[0]} 最低 {round(home[mi]['lo'])}°"
        half = d.textlength(low, font=_font(40)) / 2 + 16
        lx = max(cx0 + half, min(cx0 + dayw * (mi + 0.5), cx1 - half))
        d.rounded_rectangle([lx - half, cy1 - 76, lx + half, cy1 - 12], 14, fill=CARD)
        txt(lx, cy1 - 44, low, 40, RED, "mm")
        bw = dayw
        for i, day in enumerate(home):
            x0 = cx0 + i * bw + 3
            wknd = date.fromisoformat(day["date"]).weekday() >= 5
            d.rounded_rectangle([x0, 1050, x0 + bw - 6, 1258], 18,
                                fill="#FDE8E8" if wknd else "#E3ECFB")
            lab, wd = _label(day["date"])
            txt(x0 + (bw - 6) / 2, 1066, lab, 32, RED if wknd else BLUE, "ma")
            txt(x0 + (bw - 6) / 2, 1106, wd, 56, INK, "ma")
            txt(x0 + (bw - 6) / 2, 1176, f"{round(day['lo'])}-{round(day['hi'])}°", 31, INK, "ma")
            pop = day.get("pop")
            rain = f"雨{round(pop)}%" if pop is not None else "—"
            txt(x0 + (bw - 6) / 2, 1216, rain, 29,
                RED if (pop or 0) >= 60 else SUB, "ma")
        txt(56, 1296, "竹東逐日低–高溫（上列）；曲線為各區逐日低–高溫插值波形", 32, SUB, weight="Regular")
        txt(56, 1344, f"資料：中央氣象署一週預報・{stamp}", 32, SUB, weight="Regular")
        txt(56, 1392, "各區縣市資料約涵蓋四日，之後依竹東趨勢延伸。", 30, SUB, weight="Regular")
        img.save(path, quality=90)
        return True
    except Exception:
        return False


# 台灣本島簡化輪廓（經緯度→單位座標），五區色帶依緯度切分（STANDARD.md）
# 台灣本島輪廓（經度, 緯度），順時針自富貴角；投影時經度乘 cos(24°) 校正長寬比
