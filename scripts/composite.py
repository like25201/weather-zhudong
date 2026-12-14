#!/usr/bin/env python3
"""QPF 降雨預報併圖（P1-1）：把已下載的單張 QPF 圖用 Pillow 併成 2x2。

版式是本站自己的（竹東天氣品牌、青綠標頭），不要複製「天氣秘書／台灣颱風論壇」
的深藍標頭、logo 與配色；色階與台灣地圖沿用氣象署原圖，不重畫。

產出（放在 outdir/qpf/，與單張圖同目錄）：
- composite-12h.png：逐 12 小時 4 張（0–12 / 12–24 / 24–36 / 36–48）
- composite-6h-0-24.png：逐 6 小時 0–24h 4 張（0–6 / 6–12 / 12–18 / 18–24）
- composite-6h-24-48.png：逐 6 小時 24–48h 4 張（24–30 / 30–36 / 36–42 / 42–48）
- composite-3h.png（P2-2）：逐 3 小時 4 張（0–3 / 3–6 / 6–9 / 9–12），僅警報期間有圖才產

條件式規則（6h 編號未確認前最重要）：
- 某一組 4 張缺任何一張（檔案不存在、或 maps 清單裡沒有），就跳過該組，
  不報錯、不擋部署、不產生半成品。12h 四張已確認，正常情況一定能產；
  6h 目前 QPF_MAPS_6H 是空的，所以 6h 併圖目前一定是「跳過」，這是預期行為。
- Pillow 不可用、或單張圖讀不到，也一律跳過（回傳 []），不丟例外。
  呼叫端（fetch.py main）同樣用 try/except 包住，併圖失敗絕不擋部署。
"""
import os, re
from datetime import datetime, timedelta, timezone

TPE = timezone(timedelta(hours=8))
CYCLES = (2, 8, 14, 20)   # 6h 圖有效起點（台灣時間）；12h 圖只有 08/20
# 實測證據（2026-12-11~14 四天實測 + 圖內印字）：
#   發布 05:30/11:30/17:30/23:30 的 6h 圖，有效起點 08/14/20/02（發布+2.5h）；
#   12h 圖只在 05:30/17:30 兩報，有效起點 08/20，中午抓到的仍是早上那報。
#   圖資時間（Sent/Last-Modified）比圖內發布時間早約 0.5~1.2 小時（實測最長 69 分鐘）。
# 舊公式「圖資-2h 後取最近 02/08/14/20、12h/6h 共用」因此系統性早 6 小時，
# 且中午時 12h 偶然正確、6h 仍差 6 小時——型態隨發布時間變，不能加減常數修。

# 本站品牌色（青綠），刻意不用對方的深藍標頭配色。
BRAND, BRAND_DARK, INK, SUB, FOOT = "#0F766E", "#0B5E57", "#142038", "#55627D", "#6E767B"
TILE_W = 620          # 每格寬；原圖約 1245x1500（直式），等比縮放
HEADER_H, LABEL_H, FOOTER_H, GAP = 96, 48, 56, 8

COMPOSITES = [
    # (檔名, 標題, group, [(起,訖), ...])
    ("composite-12h.png", "逐 12 小時降雨預報併圖", "12h",
     [(0, 12), (12, 24), (24, 36), (36, 48)]),
    ("composite-6h-0-24.png", "逐 6 小時降雨預報併圖（0–24 小時）", "6h",
     [(0, 6), (6, 12), (12, 18), (18, 24)]),
    ("composite-6h-24-48.png", "逐 6 小時降雨預報併圖（24–48 小時）", "6h",
     [(24, 30), (30, 36), (36, 42), (42, 48)]),
    # P2-2：逐 3 小時併圖（僅颱風／大規模豪雨期間 4 張齊全才產，否則跳過該組）。
    ("composite-3h.png", "逐 3 小時降雨預報併圖", "3h",
     [(0, 3), (3, 6), (6, 9), (9, 12)]),
]


def parse_hours(label):
    """'0–12 小時' / '0-12 小時' -> (0, 12)，解析不到回 None。"""
    m = re.match(r"\s*(\d+)\s*[–\-]\s*(\d+)\s*小時", str(label or ""))
    return (int(m.group(1)), int(m.group(2))) if m else None


def forecast_base(issued, group="6h"):
    """由圖資時間推算該組圖的有效起點（第一格 valid start）。

    作法：圖資時間 +80 分鐘後，往下取最近的發布時刻（6h 組每 6 小時、
    12h 組每 12 小時，皆以 05:30 為錨），有效起點 = 發布 +2.5 小時。
    +80 分鐘是容許圖資時間比圖內發布時間早出現（實測最長早 69 分鐘）；
    12h/6h 必須分開算，共用起點正是舊標籤差 6 小時的根因。
    解析不到回 None，呼叫端改標相對時段，不硬湊真實時間。
    """
    try:
        t = datetime.fromisoformat(str(issued).replace(" ", "T"))
        if t.tzinfo is None:
            t = t.replace(tzinfo=TPE)
        t = t.astimezone(TPE) + timedelta(minutes=80)
    except (TypeError, ValueError):
        return None
    period = 12 if group == "12h" else 6
    anchor = t.replace(hour=5, minute=30, second=0, microsecond=0)
    while anchor > t:
        anchor -= timedelta(hours=period)
    while anchor + timedelta(hours=period) <= t:
        anchor += timedelta(hours=period)
    return anchor + timedelta(hours=2, minutes=30)


def real_span(label, base):
    """'0–12 小時' + 起算時刻 -> '12/11 08:00–20:00'；跨日寫 '12/11 20:00–12/12 02:00'。"""
    hrs = parse_hours(label)
    if not hrs or base is None:
        return label
    a, b = base + timedelta(hours=hrs[0]), base + timedelta(hours=hrs[1])
    f = lambda d: f"{d.month}/{d.day} {d:%H:%M}"
    return f"{f(a)}–{b:%H:%M}" if a.date() == b.date() else f"{f(a)}–{f(b)}"


def _font(size, weight="Regular"):
    from PIL import ImageFont
    for path, idx in (("/usr/share/fonts/opentype/noto/NotoSansCJK-%s.ttc" % weight, 3),
                      ("/usr/share/fonts/truetype/noto/NotoSansCJK-%s.ttc" % weight, 0)):
        try:
            return ImageFont.truetype(path, size, index=idx)
        except Exception:
            continue
    return ImageFont.load_default()


def _build_one(outdir, tiles, title, filename):
    """tiles: 4 個 (label, 檔案路徑, issued)。回傳輸出的相對路徑 qpf/<檔名>。"""
    from PIL import Image, ImageDraw
    imgs = [Image.open(p).convert("RGB") for _, p, _ in tiles]
    th = round(imgs[0].height * TILE_W / imgs[0].width)   # 各張等比縮到同寬
    imgs = [im.resize((TILE_W, th), Image.LANCZOS) for im in imgs]
    w = TILE_W * 2 + GAP * 3
    h = HEADER_H + (LABEL_H + th) * 2 + GAP + FOOTER_H
    img = Image.new("RGB", (w, h), "#FFFFFF")
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, w, HEADER_H], fill=BRAND)
    d.text((24, HEADER_H // 2), "竹東天氣", font=_font(44, "Bold"), fill="#FFFFFF", anchor="lm")
    d.text((w - 24, HEADER_H // 2), title, font=_font(32, "Bold"), fill="#FFFFFF", anchor="rm")
    for i, ((label, _, _), im) in enumerate(zip(tiles, imgs)):
        x = GAP + (i % 2) * (TILE_W + GAP)
        y = HEADER_H + (i // 2) * (LABEL_H + th + GAP)
        d.rectangle([x, y, x + TILE_W, y + LABEL_H], fill=BRAND_DARK)
        d.text((x + TILE_W // 2, y + LABEL_H // 2), label, font=_font(30, "Bold"),
               fill="#FFFFFF", anchor="mm")
        img.paste(im, (x, y + LABEL_H))
    issued = next((t[2] for t in tiles if t[2]), None)
    foot = "資料來源：中央氣象署定量降水預報，僅供參考，以中央氣象署官網為準"
    if issued:
        foot += f"・圖資時間 {issued}"
    d.text((w // 2, h - FOOTER_H // 2), foot, font=_font(24), fill=FOOT, anchor="mm")
    out = os.path.join(outdir, "qpf", filename)
    os.makedirs(os.path.join(outdir, "qpf"), exist_ok=True)
    img.save(out, "PNG")
    return "qpf/" + filename


def build_composites(outdir, maps):
    """maps: fetch.qpf_maps() 回傳的清單（每筆有 label/file/issued/group）。
    回傳產出的併圖描述清單（可直接放進 typhoon.json 的 composites.data）；
    任何一組不完整、或 Pillow/檔案有問題，就跳過該組，絕不丟例外。"""
    try:
        from PIL import Image  # noqa: F401  沒裝 Pillow 就整批跳過
    except ImportError:
        print("併圖：沒有 Pillow，跳過")
        return []
    by_hours = {}
    for m in maps or []:
        hrs = parse_hours(m.get("label"))
        if hrs and m.get("group") in ("12h", "6h", "3h"):
            by_hours.setdefault(m["group"], {})[hrs] = m
    # 每組用自己的圖資時間算起點（12h/6h 發布節奏不同，不可共用）
    bases = {}
    for g in ("12h", "6h"):
        iss = next((m.get("issued") for m in (maps or []) if m.get("group") == g and m.get("issued")), None)
        bases[g] = forecast_base(iss, g) if iss else None
    out = []
    for filename, title, group, spans in COMPOSITES:
        tiles = []
        ok = True
        for span in spans:
            m = by_hours.get(group, {}).get(span)
            path = os.path.join(outdir, m["file"]) if m and m.get("file") else None
            if not m or not path or not os.path.exists(path):
                ok = False
                break
            # 3h 圖的起算時刻沒有佐證，不標真實時間；12h／6h 標（6h 與 12h 同一時間發布，推算同一起算點）
            shown = real_span(m["label"], bases.get(group)) if group in ("12h", "6h") else m["label"]
            tiles.append((shown, path, m.get("issued")))
        if not ok:
            print(f"併圖跳過 {filename}：{group} {spans[0][0]}–{spans[-1][1]} 小時缺圖")
            continue
        try:
            rel = _build_one(outdir, tiles, title, filename)
        except Exception as e:
            print(f"併圖失敗 {filename}：{type(e).__name__}，跳過")
            continue
        out.append({"label": "併圖版・" + title, "file": rel,
                    "issued": tiles[0][2], "group": group, "kind": "composite"})
    return out


if __name__ == "__main__":
    import json, sys
    maps = json.load(open(sys.argv[2], encoding="utf-8")) if len(sys.argv) > 2 else []
    print(build_composites(sys.argv[1], maps))
