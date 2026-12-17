#!/usr/bin/env python3
"""首頁「逐日雨區分布」圖：雨區用 Open-Meteo 的 DWD ICON 模式格點，溫度用氣象署縣市一週預報。
只放首頁，不推 LINE。用法: rainmaps.py <site/data> <快取目錄>
版式見 STANDARD.md。任何一步失敗都沿用當天 12 小時內的舊圖，沒有就不放圖。
"""
import json, os, shutil, sys, urllib.request
from datetime import datetime, timedelta

import fetch
import morning
import warning_charts as wc

API = "https://api.open-meteo.com/v1/dwd-icon"
STEP = 0.15
LATS = [round(21.75 + STEP * i, 2) for i in range(26)]        # 21.75–25.50
LONS = [round(119.80 + STEP * i, 2) for i in range(18)]       # 119.80–122.35
BOX = (119.9, 21.85, 122.15, 25.35)                           # 西、南、東、北
MW, MH = 206, 350
REFRESH, RETRY, KEEP = timedelta(hours=6), timedelta(hours=1), timedelta(hours=12)
SCALE = [(0.5, "#C1C1C1"), (1, "#99FFFF"), (2, "#00CCFF"), (5, "#0099FF"), (10, "#0066FF"), (15, "#339900"),
         (20, "#33FF00"), (30, "#FFFF00"), (40, "#FFCC00"), (50, "#FF9900"), (70, "#FF0000")]
NODATA_SEA = "#EEF6FC"


def fetch_icon(opener=urllib.request.urlopen):
    """回傳 {日期: [緯度列][經度欄] 日雨量 mm}。任一格缺值的日期不收。"""
    points = [(a, o) for a in LATS for o in LONS]
    got = []
    for i in range(0, len(points), 100):
        part = points[i:i + 100]
        url = (f"{API}?latitude={','.join(str(a) for a, _ in part)}&longitude={','.join(str(o) for _, o in part)}"
               "&daily=precipitation_sum&timezone=Asia%2FTaipei&forecast_days=7")
        with opener(url, timeout=30) as r:
            body = json.load(r)
        body = body if isinstance(body, list) else [body]
        if len(body) != len(part):
            raise ValueError("格點數不符")
        got += [dict(zip(b["daily"]["time"], b["daily"]["precipitation_sum"])) for b in body]
    out = {}
    for day in got[0]:
        vals = [g.get(day) for g in got]
        if all(v is not None for v in vals):
            out[day] = [vals[r * len(LONS):(r + 1) * len(LONS)] for r in range(len(LATS))]
    return out


def rain_map(grid):
    """格點 → 雙線性內插上色，疊縣市界。"""
    from PIL import Image, ImageDraw
    src = Image.new("F", (len(LONS), len(LATS)))
    src.putdata([float(v) for row in grid for v in row])
    w, s, e, n = BOX
    # 輸出像素 → 格點影像座標（格點值在像素中心，故 +0.5；圖的上緣是北，列序由南到北）
    big = src.transform((MW, MH), Image.AFFINE,
                        ((e - w) / MW / STEP, 0, (w - LONS[0]) / STEP + 0.5,
                         0, (s - n) / MH / STEP, (n - LATS[0]) / STEP + 0.5),
                        resample=Image.BILINEAR)
    colors = []
    px = big.load()
    for v in (px[x, y] for y in range(MH) for x in range(MW)):
        c = NODATA_SEA
        for limit, color in SCALE:
            if v >= limit:
                c = color
        colors.append(tuple(int(c[i:i + 2], 16) for i in (1, 3, 5)))
    img = Image.new("RGB", (MW, MH))
    img.putdata(colors)
    d = ImageDraw.Draw(img)
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "tw_counties.json"), encoding="utf-8") as f:
        rings = json.load(f)["rings"]
    for ring in rings:
        d.line([((x - w) / (e - w) * MW, (n - y) / (n - s) * MH) for x, y in ring], fill="#40485A", width=1)
    return img


def render(path, rain, county, today, stamp, temp_source):
    """rain: fetch_icon()；county: {縣市: 一週要素}。四欄任一缺資料回 False。"""
    from PIL import Image, ImageDraw
    cols = wc.columns(today)
    keys = [[d.isoformat() for d in c] for c in cols]
    if any(k not in rain for ks in keys for k in ks):
        return False
    # 每個藥丸只用自己那一天；第四欄分兩顆，不合併兩天
    cells = {name: [[wc.region_cell(county, ns, [k]) for k in ks] for ks in keys] for name, ns in wc.REGIONS}
    notes = [wc.region_cell(county, dict(wc.REGIONS)["竹苗"], ks) for ks in keys]
    if any(x is None for c in cells.values() for col in c for x in col) or any(x is None for x in notes):
        return False
    img = Image.new("RGB", (1080, 1600), wc.BG)
    d = ImageDraw.Draw(img)

    def t(x, y, s, size, color=wc.INK, anchor="mm", weight="Bold"):
        d.text((x, y), s, font=wc._font(size, weight), fill=color, anchor=anchor)

    t(540, 56, "逐日雨區分布", 64, wc.BLUE)
    t(540, 118, "模式預報、非氣象署定量圖", 34, wc.RED)
    xs = [178 + i * 222 for i in range(4)]
    prev_hi = None
    for x, col, ks, note in zip(xs, cols, keys, notes):
        label = f"週{wc.WEEK[col[0].weekday()]} {col[0].day}" if len(col) == 1 else \
            f"週{wc.WEEK[col[0].weekday()]}{wc.WEEK[col[1].weekday()]} {col[0].day}–{col[1].day}"
        d.rounded_rectangle([x, 158, x + 212, 214], 28, fill=wc.BLUE)
        t(x + 106, 186, label, 32 if len(col) == 1 else 28, "#FFFFFF")
        t(x + 106, 244, wc.column_note(prev_hi, note), 28)
        prev_hi = note[1]
        grid = [[max(vals) for vals in zip(*rows)] for rows in zip(*(rain[k] for k in ks))]
        d.rounded_rectangle([x, 272, x + 212, 632], 14, fill=wc.CARD, outline=wc.LINE, width=2)
        img.paste(rain_map(grid), (x + 3, 277))
    # 色階
    t(32, 668, "日雨量 mm", 24, wc.SUB, "lm")
    for i, (limit, color) in enumerate(SCALE):
        x = 190 + i * 78
        d.rectangle([x, 652, x + 74, 668], fill=color)
        t(x + 37, 688, f"{limit:g}", 22)
    if len(cols[3]) > 1:
        t(1048, 716, "第四欄地圖取兩天中較大的日雨量", 22, wc.SUB, "rm", "Regular")
    y = 740
    for name, _ in wc.REGIONS:
        mine = name == "竹苗"
        d.rounded_rectangle([16, y, 1064, y + 88], 18, fill=wc.SEL if mine else wc.CARD,
                            outline=wc.BLUE if mine else wc.LINE, width=2)
        parts = name.split("|")
        for j, p in enumerate(parts):
            t(94, y + 44 + (j * 36 - 18 if len(parts) == 2 else 0), p, 28 if len(parts) == 2 else 34)
        for x, col, got in zip(xs, cols, cells[name]):
            if len(got) == 1:
                lo, hi, word = got[0]
                d.rounded_rectangle([x, y + 12, x + 212, y + 76], 32, fill=wc.FILL[word])
                t(x + 106, y + 44, f"{lo}–{hi}°", 40)
            else:
                for j, (day, (lo, hi, word)) in enumerate(zip(col, got)):
                    top = y + 6 + j * 40
                    d.rounded_rectangle([x, top, x + 212, top + 36], 18, fill=wc.FILL[word])
                    t(x + 106, top + 18, f"{wc.WEEK[day.weekday()]} {lo}–{hi}°", 28)
        y += 96
    lines = ["雨區：Weather data by Open-Meteo.com（DWD ICON 模式，CC BY 4.0），本站依格點內插上色",
             f"溫度：中央氣象署一週預報（{temp_source}），藥丸底色為天氣（黃晴、灰多雲陰、藍有雨）",
             f"縣市界：內政部（taiwan-atlas）・{stamp}"]
    for i, s in enumerate(lines):
        t(24, y + 22 + i * 34, s, 22, wc.SUB, "lm", "Regular")
    img.crop((0, 0, 1080, y + 122)).save(path, "JPEG", quality=90)
    return True


def county_weekly(outdir, now, key, get=fetch.get):
    """[(來源名稱, 讀取函式)]：縣市預報優先，抓不到用代表鄉鎮。"""
    return (("縣市預報", lambda: morning.counties(get("F-D0047-091", key))),
            ("各縣市代表鄉鎮", lambda: morning.seat_weekly(outdir, now)))


def run(outdir, cache, now, key, get_rain=fetch_icon, sources=None):
    os.makedirs(cache, exist_ok=True)
    meta_path, pic = os.path.join(cache, "meta.json"), os.path.join(cache, "raindays.jpg")
    meta = morning.load(meta_path, {}) or {}
    today = now.date().isoformat()

    def age(k):
        return now - datetime.fromisoformat(meta[k]) if meta.get(k) else None

    fresh = meta.get("date") == today and age("made") is not None and age("made") < REFRESH and os.path.exists(pic)
    waiting = age("tried") is not None and age("tried") < RETRY      # 失敗後一小時內不重打
    if not fresh and not waiting:
        meta["tried"] = now.isoformat(timespec="seconds")
        try:
            rain = get_rain()
            for source, load in sources or county_weekly(outdir, now, key):
                try:
                    if render(pic + ".tmp.jpg", rain, load(), now.date(), f"{now:%m/%d %H:%M} 產圖", source):
                        os.replace(pic + ".tmp.jpg", pic)
                        meta = {"date": today, "made": meta["tried"]}
                        print("逐日雨區圖已產生，溫度來源：", source)
                        break
                except Exception as e:
                    print("逐日雨區圖：溫度讀不到", source, type(e).__name__)
            else:
                print("逐日雨區圖：資料不足，不產圖")
        except Exception as e:
            print("逐日雨區圖失敗", type(e).__name__, getattr(e, "code", ""))
        morning.dump(meta_path, meta)
    if meta.get("date") == today and age("made") is not None and age("made") <= KEEP and os.path.exists(pic):
        os.makedirs(outdir, exist_ok=True)
        shutil.copyfile(pic, os.path.join(outdir, "raindays.jpg"))
        morning.dump(os.path.join(outdir, "raindays.json"), {"date": today, "made": meta["made"], "file": "raindays.jpg"})


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2], datetime.now(fetch.TPE), os.environ.get("CWA_API_KEY", "").strip())
