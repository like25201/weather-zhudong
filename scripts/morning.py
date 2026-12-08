#!/usr/bin/env python3
"""天氣早報：五區彙整、產圖、LINE 推圖。
用法: morning.py need|build <輸出目錄> <狀態目錄>   或   morning.py push <狀態目錄>
環境變數 MORNING_MODE: auto（排程）/ preview（只產圖）/ send（立刻產圖並傳送）"""
import json, os, re, shutil, sys, urllib.error, urllib.parse, urllib.request, uuid
from datetime import datetime, time as clock

import fetch
import notify

START, FALLBACK, END = clock(5, 40), clock(6, 10), clock(8, 0)   # 開始、不再等雨量圖、放棄

REGIONS = [("北～苗", ["臺北市", "新北市", "桃園市", "新竹市", "新竹縣", "苗栗縣"]),
           ("中～嘉", ["臺中市", "彰化縣", "南投縣", "雲林縣", "嘉義市", "嘉義縣"]),
           ("南高屏", ["臺南市", "高雄市", "屏東縣"]),
           ("基、宜", ["基隆市", "宜蘭縣"]),
           ("花、東", ["花蓮縣", "臺東縣"])]
PERIODS = [(6, 12), (12, 18), (18, 24)]
BG, CARD, INK, SUB, LINE, BLUE, TEAL = "#F2F5FB", "#FFFFFF", "#142038", "#55627D", "#D9E1EF", "#1747A6", "#0891B2"


def county_summary(el, day):
    """el: fetch.town_forecast 格式。day: 'YYYY-MM-DD'。回傳 (低溫, 高溫, [早,中,晚 降雨機率], 天氣文字清單)。"""
    def rows(name, key):
        for r in el.get(name, []):
            t = r.get("t") or ""
            if t.startswith(day) and r.get(key) is not None:
                yield int(t[11:13]), r[key]
    temps = [float(v) for h, v in rows("溫度", "Temperature") if h >= 6]
    pops = []
    for a, b in PERIODS:
        got = [int(v) for h, v in rows("3小時降雨機率", "ProbabilityOfPrecipitation") if a <= h < b]
        pops.append(max(got) if got else None)
    wx = [v for h, v in rows("天氣現象", "Weather") if h >= 6]
    return (min(temps) if temps else None, max(temps) if temps else None, pops, wx)


def mean(vals):
    vals = [v for v in vals if v is not None]
    return sum(vals) / len(vals) if vals else None


def regions(summaries):
    """summaries: {縣市: county_summary}。區域值＝各縣市平均；缺資料回 None，不補值。"""
    out = []
    for name, counties in REGIONS:
        got = [summaries[c] for c in counties if c in summaries]
        lo, hi = mean(g[0] for g in got), mean(g[1] for g in got)
        pops = []
        for i in range(3):
            p = mean(g[2][i] for g in got)
            pops.append(None if p is None else int(p / 10 + 0.5) * 10)
        out.append({"name": name, "lo": None if lo is None else round(lo), "hi": None if hi is None else round(hi),
                    "pops": pops, "wx": [w for g in got for w in g[3]], "count": len(got), "total": len(counties)})
    return out


def kind(r):
    if not r["wx"] and all(p is None for p in r["pops"]):
        return None
    peak = max((p for p in r["pops"] if p is not None), default=0)
    share = lambda c: sum(c in w for w in r["wx"]) / max(1, len(r["wx"]))
    if peak >= 60:
        return "rain"
    if peak >= 40 or share("雨") >= 0.25:
        return "sunrain"
    if share("陰") > 0.5:
        return "cloud"
    return "sun" if share("晴") > 0.5 else "suncloud"


def phrase(r):
    hi = r["hi"]
    if hi is None:
        return "無資料"
    wet = max((p for p in r["pops"] if p is not None), default=0) >= 60
    if hi <= 20:
        return "濕冷" if wet else "偏冷"
    if wet:
        return "有雨濕涼" if hi <= 26 else "有雨偏悶"
    if hi >= 29:
        return "溫暖偏熱"
    return "舒適溫暖" if hi >= 24 else "涼爽舒適"


def font(size, weight="Regular"):
    from PIL import ImageFont
    return ImageFont.truetype(f"/usr/share/fonts/opentype/noto/NotoSansCJK-{weight}.ttc", size, index=3)


def icon(d, x, y, k):
    """原創簡易圖示，(x, y) 為中心。"""
    if k is None:
        return
    if k in ("sun", "suncloud", "sunrain"):
        sx, sy = (x, y) if k == "sun" else (x - 28, y - 30)
        d.ellipse([sx - 34, sy - 34, sx + 34, sy + 34], fill="#F5B83D")
    if k == "sun":
        return
    c = "#8FA3C4"
    d.ellipse([x - 62, y - 16, x - 6, y + 36], fill=c)
    d.ellipse([x - 32, y - 44, x + 36, y + 34], fill=c)
    d.ellipse([x + 8, y - 18, x + 64, y + 36], fill=c)
    d.rounded_rectangle([x - 52, y + 8, x + 54, y + 36], 14, fill=c)
    if k in ("rain", "sunrain"):
        for dx in (-34, -2, 30):
            d.line([x + dx + 8, y + 50, x + dx - 2, y + 76], fill=TEAL, width=8)


def paste_fit(img, d, box, path, label):
    d.rounded_rectangle(box, 22, fill=CARD, outline=LINE, width=2)
    x0, y0, x1, y1 = box
    d.text((x0 + 22, y0 + 14), label, font=font(32, "Bold"), fill=BLUE)
    from PIL import Image
    inner = (x1 - x0 - 24, y1 - y0 - 80)
    if path:
        m = Image.open(path).convert("RGB")
        m.thumbnail(inner)
        img.paste(m, (x0 + 12 + (inner[0] - m.width) // 2, y0 + 68 + (inner[1] - m.height) // 2))
    else:
        d.text(((x0 + x1) // 2, (y0 + y1) // 2), "暫無圖資", font=font(30), fill=SUB, anchor="mm", align="center")


def render(path, now, regs, note, surface=None, rainmap=None):
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (1080, 1440), BG)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([24, 24, 1056, 140], 26, fill=BLUE)
    d.text((540, 82), f"{now:%m/%d}（{'一二三四五六日'[now.weekday()]}） 竹東天氣早報", font=font(54, "Bold"), fill="#FFFFFF", anchor="mm")
    paste_fit(img, d, (24, 164, 528, 804), surface, "地面天氣圖")
    paste_fit(img, d, (552, 164, 1056, 804), rainmap, "今日雨量預報")
    d.rounded_rectangle([24, 828, 1056, 1364], 26, fill=CARD, outline=LINE, width=2)
    w = 1032 / 5
    for i, r in enumerate(regs):
        x = int(24 + w * i + w / 2)
        if i:
            d.line([x - w / 2, 852, x - w / 2, 1340], fill=LINE, width=2)
        d.text((x, 872), r["name"], font=font(40, "Bold"), fill=INK, anchor="mm")
        icon(d, x, 962, kind(r))
        base = 1178
        for j, (p, tag) in enumerate(zip(r["pops"], "早中晚")):
            bx = x - 60 + j * 60
            h = 0 if p is None else int(p * 0.9)
            if h:
                d.rounded_rectangle([bx - 20, base - h, bx + 20, base], 6, fill=TEAL if p < 60 else BLUE)
            d.text((bx, base - h - 18), "–" if p is None else f"{p}", font=font(24), fill=SUB, anchor="mm")
            d.line([bx - 26, base, bx + 26, base], fill=LINE, width=3)
            d.text((bx, base + 24), tag, font=font(26), fill=SUB, anchor="mm")
        d.text((x, 1254), phrase(r), font=font(34, "Bold"), fill=INK, anchor="mm")
        temp = "–" if r["lo"] is None else f"{r['lo']}–{r['hi']}°"
        d.text((x, 1312), temp, font=font(40, "Bold"), fill=BLUE, anchor="mm")
    d.text((540, 1388), "長條為降雨機率（%）。各區為所含縣市平均。資料：中央氣象署", font=font(24), fill=SUB, anchor="mm")
    d.text((540, 1420), note, font=font(24), fill=SUB, anchor="mm")
    img.save(path, "JPEG", quality=85, optimize=True)   # LINE 預覽圖上限 1 MB


def load(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def dump(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)


def due(now):
    return START <= now.time() < END


def made_today(state, now, statedir):
    return bool(state) and state.get("date") == now.date().isoformat() and os.path.exists(os.path.join(statedir, "img.jpg"))


def scheduled(state):
    """這張是 05:40 之後由排程做的（或已在時段內傳出）。"""
    return datetime.fromisoformat(state["made"]).time() >= START and (state.get("mode") == "auto" or state.get("sent", False))


def need(state, now, mode, statedir):
    """要不要重新產圖。時段內只認 05:40 之後做的圖。"""
    if mode in ("preview", "send"):
        return not (made_today(state, now, statedir) and state.get("sent") and mode == "preview")
    if not due(now):
        return False
    return not (made_today(state, now, statedir) and scheduled(state))


def counties(records):
    out = {}
    for group in records.get("Locations", []):
        for loc in group.get("Location", []):
            name = (loc.get("LocationName") or "").replace("台", "臺")
            el = {}
            for e in loc.get("WeatherElement", []):
                rows = []
                for t in e.get("Time", []):
                    row = {"t": t.get("DataTime") or t.get("StartTime")}
                    for ev in t.get("ElementValue", []):
                        for k, v in ev.items():
                            row[k] = None if v in ("", " ", "-", "-99", None) else v
                    rows.append(row)
                el[e.get("ElementName")] = rows
            out[name] = el
    return out


def surface_chart(key, path, get=fetch.download):
    """氣象署地面天氣圖。失敗回 None（早報照做）。"""
    try:
        q = urllib.parse.urlencode({"Authorization": key, "downloadType": "WEB", "format": "JSON"})
        meta = get(fetch.FILEAPI + "F-C0035-001?" + q).decode("utf-8-sig", "replace")
        url = re.search(r'(?:ProductURL|uri)["\']?\s*[>:]\s*["\']?(https?:[^"\'<\s]+)', meta, re.I).group(1)
        body = get(url.replace("\\/", "/"))
        if not any(body.startswith(m) for m, _ in fetch.IMAGE_TYPES):
            raise ValueError("不是圖片")
        with open(path, "wb") as f:
            f.write(body)
        return path
    except Exception as e:
        print("地面天氣圖失敗", type(e).__name__)
        return None


def rain_map(outdir, now):
    """回傳 (圖檔路徑或 None, 圖資時間或 None, 是否為今天清晨後的版本)。"""
    maps = ((load(os.path.join(outdir, "typhoon.json"), {}) or {}).get("maps") or {}).get("data") or []
    m = next((x for x in maps if x["label"].startswith("0")), None)
    if not m:
        return None, None, False
    issued = datetime.fromisoformat(m["issued"]) if m.get("issued") else None
    fresh = bool(issued) and issued.date() == now.date() and issued.hour >= 4
    if issued and (now.date() - issued.date()).days > 0:
        return None, issued, False                      # 昨天以前的圖不放
    return os.path.join(outdir, m["file"]), issued, fresh


def build(outdir, statedir, now, mode, key, get_records=None, chart=surface_chart, draw=render):
    state_path = os.path.join(statedir, "state.json")
    state = load(state_path)
    if not need(state, now, mode, statedir):
        return False
    rain_path, issued, fresh = rain_map(outdir, now)
    if mode == "auto" and not fresh and now.time() < FALLBACK:
        print("早報：雨量圖尚未更新，下一輪再試")
        return False
    records = (get_records or (lambda: fetch.get("F-D0047-089", key)))()
    data = counties(records)
    summaries = {c: county_summary(data[c], now.date().isoformat()) for _, cs in REGIONS for c in cs if c in data}
    regs = regions(summaries)
    if any(r["hi"] is None for r in regs):
        # 只印名稱（公開資訊），方便查格式
        first = next(iter(data.values()), {})
        raise ValueError(f"縣市預報不完整：地點 {list(data)[:3]}，要素 {list(first)}")
    os.makedirs(statedir, exist_ok=True)
    surface = chart(key, os.path.join(statedir, "surface"))
    note = f"產圖 {now:%m/%d %H:%M}"
    note += f"。雨量圖 {issued:%m/%d %H:%M} 版" if issued else "。雨量圖時間不明"
    draw(os.path.join(statedir, "img.jpg"), now, regs, note, surface, rain_path)
    # 05:40 之前手動傳過的，不能擋掉當天排程
    same_day = bool(state) and state.get("date") == now.date().isoformat() and datetime.fromisoformat(state["made"]).time() >= START
    dump(state_path, {"date": now.date().isoformat(), "made": now.isoformat(timespec="seconds"), "mode": mode,
                      "sent": same_day and state.get("sent", False)})
    print("早報已產生", [(r["name"], r["lo"], r["hi"], r["pops"], r["count"], r["total"]) for r in regs])
    return True


def publish(outdir, statedir, now):
    """每次部署都把今天的早報放進網站。"""
    state = load(os.path.join(statedir, "state.json"))
    if not made_today(state, now, statedir):
        return None
    name = f"morning-{now:%Y%m%d}-{datetime.fromisoformat(state['made']):%H%M}.jpg"
    os.makedirs(outdir, exist_ok=True)
    # 保留最近 7 張，LINE 聊天室裡的舊圖連結才不會馬上失效
    hist = os.path.join(statedir, "hist")
    os.makedirs(hist, exist_ok=True)
    shutil.copyfile(os.path.join(statedir, "img.jpg"), os.path.join(hist, name))
    files = sorted(os.listdir(hist))
    for old in files[:-7]:
        os.remove(os.path.join(hist, old))
    for f in files[-7:]:
        shutil.copyfile(os.path.join(hist, f), os.path.join(outdir, f))
    dump(os.path.join(outdir, "morning.json"), {"date": state["date"], "file": name, "made": state["made"]})
    return name


def push_image(token, user, url, retry_key, opener=urllib.request.urlopen):
    req = urllib.request.Request(
        notify.PUSH_URL, method="POST",
        data=json.dumps({"to": user, "messages": [{"type": "image", "originalContentUrl": url, "previewImageUrl": url}]}).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}", "X-Line-Retry-Key": retry_key})
    try:
        with opener(req, timeout=30) as r:
            return r.status == 200
    except urllib.error.HTTPError as e:
        if e.code == 409:
            return True
        print(f"早報推播失敗 HTTP {e.code}")
    except Exception as e:
        print(f"早報推播失敗 {type(e).__name__}")
    return False


def push(statedir, now, mode, env, sender=push_image):
    state_path = os.path.join(statedir, "state.json")
    state = load(state_path)
    if mode == "preview" or not made_today(state, now, statedir):
        return False
    if mode == "auto" and (state.get("sent") or not due(now) or not scheduled(state)):
        return False
    token, user, site = (env.get(k, "").strip() for k in ("LINE_TOKEN", "LINE_USER_ID", "SITE_URL"))
    if not (token and user and site):
        print("早報：缺少 LINE 設定，未傳送")
        return False
    url = f"{site.rstrip('/')}/data/morning-{now:%Y%m%d}-{datetime.fromisoformat(state['made']):%H%M}.jpg"
    # 排程：同一天固定的 retry key，避免重複傳；手動傳送每次都是新的
    key = str(uuid.uuid5(uuid.NAMESPACE_URL, "morning/" + state["date"])) if mode == "auto" else str(uuid.uuid4())
    if not sender(token, user, url, key):
        return False
    dump(state_path, {**state, "sent": True})
    print("早報已推播")
    return True


def main(argv, env=os.environ):
    now = datetime.now(fetch.TPE)
    mode = env.get("MORNING_MODE") or "auto"
    cmd = argv[0]
    if cmd == "need":
        state = load(os.path.join(argv[2], "state.json"))
        print(f"need={'true' if need(state, now, mode, argv[2]) else 'false'}")
    elif cmd == "build":
        try:
            build(argv[1], argv[2], now, mode, env.get("CWA_API_KEY", "").strip())
        except Exception as e:
            msg = str(e) if isinstance(e, (RuntimeError, ValueError)) else type(e).__name__
            print("早報產生失敗", msg)
        publish(argv[1], argv[2], now)
    elif cmd == "push":
        push(argv[1], now, mode, env)


if __name__ == "__main__":
    main(sys.argv[1:])
