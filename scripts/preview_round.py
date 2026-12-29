#!/usr/bin/env python3
"""任務 20261229-01／20261228-01 完整真值預覽輪。只產圖，不傳任何推播、不部署網站。
用法: preview_round.py fetch   <資料目錄>
      preview_round.py morning <資料目錄> <輸出目錄> [早報狀態檔]
      preview_round.py evening <資料目錄> <輸出目錄> <20261228-01 分支的 scripts 目錄>
護欄：先拿掉 LINE／ntfy 環境變數，並把 urllib 鎖成「只准 GET／HEAD，且不准連推播主機」。"""
import json, os, shutil, sys, tempfile, urllib.parse, urllib.request
from datetime import datetime, timedelta

SECRETS = ("LINE_TOKEN", "LINE_USER_ID", "LINE_CHANNEL_ACCESS_TOKEN", "NTFY_TOPIC", "SITE_URL")
BLOCKED = ("line.me", "ntfy.sh")
DAY = "2026-12-29"
_open = urllib.request.OpenerDirector.open


def guarded_open(self, req, data=None, *args, **kw):
    url = req if isinstance(req, str) else req.full_url
    method = "GET" if isinstance(req, str) else req.get_method()
    host = urllib.parse.urlparse(url).hostname or ""
    if data is not None or method not in ("GET", "HEAD") or any(host == b or host.endswith("." + b) for b in BLOCKED):
        raise RuntimeError(f"預覽模式禁止對外傳送：{method} {host}")
    return _open(self, req, data, *args, **kw)


def lock_down(env=os.environ):
    for name in SECRETS:
        env.pop(name, None)
    urllib.request.OpenerDirector.open = guarded_open


def stamp_notes(src, dst, notes, font, bg="#F2F5FB"):
    """圖下方加資料來源說明（資料時點要跟著圖走），另存手機寬度縮圖。"""
    from PIL import Image, ImageDraw
    with Image.open(src) as m:
        out = Image.new("RGB", (m.width, m.height + 24 + 34 * len(notes)), bg)
        out.paste(m.convert("RGB"), (0, 0))
        d = ImageDraw.Draw(out)
        for i, line in enumerate(notes):
            d.text((32, m.height + 12 + 34 * i), line, font=font(24, "Regular"), fill="#55627D")
    out.save(dst, "JPEG", quality=90)
    out.resize((360, round(out.height * 360 / out.width)), Image.LANCZOS).save(
        dst.replace(".jpg", "-phone.jpg"), "JPEG", quality=90)


def county_report(data, day, morning):
    """各縣市當天 低/高、三時段降雨機率、天氣現象、濕度、資料第一個時點（公開資料，供核對）。"""
    lines = [f"縣市預報 F-D0047-089，{day} 6 時後"]
    for _, cs in morning.REGIONS:
        for c in cs:
            if c not in data:
                lines.append(f"{c}：缺")
                continue
            lo, hi, pops, wx, rh = morning.county_summary(data[c], day)
            first = min((r["t"] for r in data[c].get("溫度", []) if r.get("t")), default="缺")
            lines.append(f"{c}：{lo}/{hi}°　降雨機率 早/中/晚 {pops}　現象 {'、'.join(dict.fromkeys(wx)) or '缺'}"
                         f"　濕度最高 {rh}　資料起 {first}")
    return lines


def write(path, lines):
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines))


def run_fetch(datadir):
    import feel, fetch
    fetch.main(datadir)
    feel.download(datadir, datetime.now(fetch.TPE))


def run_morning(datadir, outdir, seed=None):
    import fetch, morning
    now = datetime.now(fetch.TPE)
    if now.date().isoformat() != DAY:
        sys.exit(f"今天不是 {DAY}，早報預覽不做（避免拿別天資料冒充）")
    key = os.environ["CWA_API_KEY"].strip()
    state = morning.load(seed) if seed else None
    prev = morning.previous_temps(state, now)
    source = "昨日竹苗高低溫：main 早報快取"
    if not prev:            # 快取沒有就用 12/28 05:42 早報 log 的真值
        prev, source = [11, 21], "昨日竹苗高低溫：12/28 05:42 早報 log（run 52175629587）"
    seen = {}

    def records():
        seen["records"] = fetch.get("F-D0047-089", key)
        return seen["records"]

    with tempfile.TemporaryDirectory() as statedir:
        morning.dump(os.path.join(statedir, "state.json"), {"date": DAY, "prev_temps": prev, "made": f"{DAY}T00:00:00+08:00"})
        morning.build(datadir, statedir, now, "preview", key, get_records=records)
        fc = morning.load(os.path.join(datadir, "forecast.json")) or {}
        rain_path, issued, _ = morning.rain_map(datadir, now)
        report = [f"20261229-01 早報預覽　產圖 {now:%m/%d %H:%M}（台北）", source,
                  f"雨量圖版次 {issued:%m/%d %H:%M}" if rain_path and issued else "雨量圖：抓不到",
                  f"竹東逐時抓取 {(fc.get('hourly') or {}).get('fetched', '缺')}"]
        report += county_report(morning.counties(seen["records"]), DAY, morning)
        saved = morning.load(os.path.join(statedir, "state.json"))
        report += [f"竹東行：{saved.get('home')}", f"判讀：{saved.get('judgement')}", f"結論行：{saved.get('headline')}"]
        stamp_notes(os.path.join(statedir, "img.jpg"), os.path.join(outdir, "morning-20261229-01.jpg"),
                    ["【分支預覽・未推播】任務 20261229-01",
                     f"氣象署資料 {now:%m/%d %H:%M} 抓取（非 05:40 早報當時版本）；體感：Open-Meteo 模式",
                     source], morning.font)
    write(os.path.join(outdir, "morning-data.txt"), report)


def evening_forecast(real):
    """竹東全部用任務板真值；台北低溫沿用本次抓的氣象署資料。"""
    t = lambda h, d=DAY: f"{d}T{h:02d}:00:00+08:00"
    rows = lambda key, pairs: [{"t": t(h), key: v} for h, v in pairs]
    # 任務板只給當天範圍 15–20°（沒給逐時），這三點只用來帶出最低最高
    hourly = {"溫度": rows("Temperature", [(6, "15"), (12, "20"), (18, "17")]),
              "3小時降雨機率": rows("ProbabilityOfPrecipitation", [(0, "70"), (6, "70"), (12, "60"), (18, "70")]),
              "天氣現象": rows("Weather", [(h, "短暫雨") for h in range(6, 24, 3)]),
              "相對濕度": rows("RelativeHumidity", [(6, "94"), (9, "95")])}
    days = ((DAY, "15", "20", "70"), ("2026-12-30", "16", "24", "20"), ("2026-12-31", "15", "24", "50"))
    el = lambda key, i: [{"t": d[0] + "T06:00:00+08:00", key: d[i]} for d in days]
    return {"hourly": {"ok": True, "fetched": "2026-12-29T08:22:00+08:00", "data": hourly},
            "weekly": {"ok": True, "data": {"最低溫度": el("MinTemperature", 1), "最高溫度": el("MaxTemperature", 2),
                                            "12小時降雨機率": el("ProbabilityOfPrecipitation", 3)}},
            "taipei": (real or {}).get("taipei") or {}}


def evening_felt(now):
    """任務板只給最低體感約 14°（07 時）。其他小時是占位值，只為了讓「整天齊全」成立，圖上不會出現。"""
    return {"fetched": now.isoformat(),
            "data": [{"t": f"{DAY}T{h:02d}:00", "at": 14 if h == 7 else 15} for h in range(24)]}


def run_evening(datadir, outdir, old_scripts):
    sys.path.insert(0, os.path.abspath(old_scripts))
    import evening, eveningcard, fetch, morning
    fetched = datetime.now(fetch.TPE)
    now = datetime(2026, 12, 28, 19, 2, tzinfo=fetch.TPE)      # 重現 12/28 晚報：明天＝12/29
    key = os.environ["CWA_API_KEY"].strip()
    real = morning.load(os.path.join(datadir, "forecast.json"))
    seen = {}

    def get(dataset, k):
        seen[dataset] = fetch.get(dataset, k)
        return seen[dataset]

    card = {"today_hi": None}
    text, _ = evening.compose(evening_forecast(real), now, key, get, evening_felt(now), card)
    if card.get("card_felt"):                                  # 體感來源是氣象署逐時體感欄，不是模式
        card["card_felt"] = card["card_felt"].replace("（模式估算）", "")
    card["card_source"] = "資料：中央氣象署（體感取逐時體感欄）"
    report = [f"20261228-01 晚報圖卡預覽　產圖 {fetched:%m/%d %H:%M}（台北），重現 12/28 晚上看 12/29",
              "竹東氣溫、天氣現象、濕度、之後兩天、體感：任務板真值（forecast.json 12/29 08:22 版與裁決文字）",
              "竹東四時段降雨 70/70/60/70：Liu 12/28 19:01 晚報截圖",
              "五區（20261228-01 分支仍是五區）、台北低溫、低溫特報：本輪抓氣象署（本分支預覽輪）",
              f"狀態 {card['verdict']['state']}｜主標 {card['verdict']['head']}｜依據 {card['verdict']['basis']}"]
    if "F-D0047-089" in seen:
        report += county_report(morning.counties(seen["F-D0047-089"]), DAY, morning)
    text = text.replace("（模式估算）", "").replace("；體感：Open-Meteo 模式（CC BY 4.0）", "（體感取逐時體感欄）")
    report += ["", "文字版：", text]
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "card.jpg")
        eveningcard.draw(card, "【分支預覽・未推播】").save(src, "JPEG", quality=92)
        stamp_notes(src, os.path.join(outdir, "evening-20261228-01.jpg"),
                    ["竹東數字：任務板真值（08:22 版）；降雨四時段：Liu 12/28 19:01 截圖",
                     f"五區、台北低溫、特報：氣象署 {fetched:%m/%d %H:%M} 抓取"], morning.font)
    write(os.path.join(outdir, "evening-data.txt"), report)


def main(argv):
    lock_down()
    cmd = argv[0]
    if cmd == "fetch":
        run_fetch(argv[1])
    elif cmd == "morning":
        os.makedirs(argv[2], exist_ok=True)
        run_morning(argv[1], argv[2], argv[3] if len(argv) > 3 else None)
    elif cmd == "evening":
        os.makedirs(argv[2], exist_ok=True)
        run_evening(argv[1], argv[2], argv[3])
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
