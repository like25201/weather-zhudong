#!/usr/bin/env python3
"""天氣晚報：約 19:00 推一次 LINE（圖卡＋一行摘要；圖出不來就傳文字版）。
內容：明天竹東重點、冷空氣分級、趨勢、低溫特報、五區。
用法: evening.py build <資料目錄> <狀態檔> <圖卡目錄> <待送檔>    部署前：產圖放進網站
      evening.py send  <資料目錄> <狀態檔> <待送檔>              部署後：傳 LINE
環境變數 EVENING_MODE: auto（排程，19:00–21:00）/ preview（只印不傳）/ send（立刻傳）
         DEPLOYED: true 表示網站部署成功（圖片網址可用），否則傳文字版"""
import json, os, shutil, sys, time, urllib.error, urllib.request, uuid
from datetime import datetime, time as clock, timedelta

import coldalert
import eveningcard
import feel
import fetch
import insights
import morning
import notify
import verdict

START, END = clock(19, 0), clock(21, 0)
WAIT_UNTIL = clock(20, 0)     # 竹東預報整份缺的時候，這之前先不發、等下一輪
MAX_TRIES = 6                 # 同一晚 LINE 傳送最多試幾次（每 10 分鐘一輪）
STALE_LIMIT = timedelta(hours=12)
SLOTS = (("清晨", 0, 6), ("上午", 6, 12), ("下午", 12, 18), ("晚上", 18, 24))
TREND_STEP = 3                # 高溫差達這個值（°C）才寫回升／下降
IMAGE_WAIT, IMAGE_EVERY = 90, 10   # 部署後等圖片網址可讀的上限／間隔（秒），逾時傳文字版
KEEP = 7                      # 網站保留最近幾張晚報圖（聊天室舊圖才不會馬上失效）


def md(iso):
    return f"{int(iso[5:7])}/{int(iso[8:10])}"


def usable(sec, now):
    """(資料, 註記)。超過 12 小時或時間不明的沿用舊資料不用。"""
    if not isinstance(sec, dict) or not sec.get("data"):
        return None, ""
    if not sec.get("stale"):
        return (sec["data"], "") if sec.get("ok") else (None, "")
    try:
        fetched = datetime.fromisoformat(sec["fetched"])
        if now - fetched > STALE_LIMIT:
            return None, ""
    except (KeyError, TypeError, ValueError):
        return None, ""
    return sec["data"], f"（沿用 {fetched:%m/%d %H:%M} 抓的舊資料）"


def _rows(hourly, element, key, day):
    for r in (hourly or {}).get(element, []):
        t, v = r.get("t") or "", insights._num(r.get(key))
        if t.startswith(day) and v is not None:
            yield int(t[11:13]), v


def home_lines(hourly, day, felt=None, card=None):
    """明天竹東：高低溫、溫差、各時段降雨機率（取自逐時預報，和網站逐時表同一份）。"""
    card = {} if card is None else card
    temps = list(_rows(hourly, "溫度", "Temperature", day))
    hours = [h for h, _ in temps]
    # 清晨和午後都要有值，才能說是整天的高低溫
    if hours and min(hours) <= 6 and max(hours) >= 15:
        lo, hi = min(v for _, v in temps), max(v for _, v in temps)
        card.update(temp=f"{lo:g}–{hi:g}°", diff=f"{hi - lo:g}°", lo=lo, hi=hi)
        out = [f"氣溫 {card['temp']}，溫差 {card['diff']}" + (f"，{felt}" if felt else "")]
    else:
        card.update(temp=None, diff=None, lo=None, hi=None)
        out = ["氣溫：明天整天的逐時資料不齊，不寫高低溫"]
    card["felt"] = felt if card["temp"] else None
    pops = list(_rows(hourly, "3小時降雨機率", "ProbabilityOfPrecipitation", day))
    if not pops:
        card.update(pops=[], pop_values=[])
        return out + ["降雨機率：無資料"]
    card.update(pops=[], pop_values=[])
    for name, a, b in SLOTS:
        got = [v for h, v in pops if a <= h < b]
        card["pops"].append((name, f"{max(got):g}%" if got else "無資料"))
        card["pop_values"].append(int(max(got)) if got else None)
    return out + ["降雨機率：" + "、".join(f"{n} {v}" for n, v in card["pops"])]


def cold_line(taipei, day, card=None):
    card = {} if card is None else card
    lo = (taipei or {}).get(day)
    if lo is None:
        card.update(taipei=None, level="不定級")
        return "冷空氣：沒有台北預報資料，不定級"   # 查不到≠沒事，照寫
    word = insights.cold_wording(lo)
    card.update(taipei=f"{lo:g}°", level=word.replace("預報達", "") if word else "未達分級")
    return f"冷空氣：台北低溫 {lo:g}°，{word}" if word else None   # 未達分級不寫


def trend_line(days, tomorrow, card=None):
    """明天之後兩天（和網站一週預報同一份日資料）。"""
    card = {} if card is None else card
    base = datetime.fromisoformat(tomorrow).date()
    by = {d.get("date"): d for d in days or []}
    parts, last_hi = [], None
    card["next"] = []
    for n in (1, 2):
        iso = (base + timedelta(days=n)).isoformat()
        d = by.get(iso) or {}
        if d.get("lo") is None or d.get("hi") is None:
            parts.append(f"{md(iso)} 無資料")
            card["next"].append((md(iso), "無資料", ""))
            continue
        temp = f"{d['lo']:g}–{d['hi']:g}°"
        pop = "" if d.get("pop") is None else f"雨{d['pop']:g}%"
        parts.append(f"{md(iso)} {temp}" + (f" {pop}" if pop else ""))
        card["next"].append((md(iso), temp, pop))
        if n == 2:
            last_hi = d["hi"]
    text = "之後兩天：" + "、".join(parts)
    card["trend"] = ""
    first_hi = (by.get(tomorrow) or {}).get("hi")
    if first_hi is not None and last_hi is not None:
        diff = last_hi - first_hi
        word = "回升" if diff >= TREND_STEP else "下降" if diff <= -TREND_STEP else "變化不大"
        card["trend"] = f"高溫{word}"
        text += f"；高溫{word}"
    return text


def alert_line(key, now, get, card=None):
    """和低溫特報推播共用資料集與解析。只涵蓋低溫特報。"""
    card = {} if card is None else card
    try:
        if not key:
            raise ValueError("缺授權碼")
        act = coldalert.parse(get(coldalert.DATASET, key), now)
    except Exception as e:
        print("晚報：低溫特報讀不到", type(e).__name__)
        card["alert"] = {"state": "unknown"}
        return "低溫特報：抓不到，未確認"
    if act is None:
        card["alert"] = {"state": "none"}
        return None                                  # 沒有特報不寫；抓不到仍寫「未確認」
    color = lambda r: coldalert.NAME[r] + "燈號" if r else "燈號未標示"
    if not act["areas"]:
        home = "竹東是否在內未標示"
    else:
        home = f"竹東在名單內（{color(act['zhudong'])}）" if act["zhudong"] else "竹東不在名單內"
    until = f"{act['expires'].astimezone(fetch.TPE):%m/%d %H:%M}"
    card["alert"] = {"state": "active", "color": color(act["rank"]), "home": home, "until": until}
    return f"低溫特報：最高{color(act['rank'])}，{home}，到 {until}"


def region_lines(key, day, get, card=None):
    """六區明天（和早報同一算法）。缺的區照寫無資料。"""
    card = {} if card is None else card
    card["regions"] = []
    try:
        data = morning.counties(get("F-D0047-089", key))
        summaries = {c: morning.county_summary(data[c], day) for _, cs in morning.REGIONS for c in cs if c in data}
        regs = morning.regions(summaries)
        for line in morning.span_log(summaries):
            print("晚報五區區間", line)
    except Exception as e:
        print("晚報：五區預報讀不到", type(e).__name__)
        return ["各區：縣市預報抓不到"]
    out = ["六區（明天 6 時後，區內最低到最高）"]
    for r in regs:
        if r["name"] in morning.MERGED:          # 只記在 log，供核對體感詞依據
            wet, total = morning.rain_slots(r)
            rh = "無資料" if r["rh"] is None else f"{r['rh']:.0f}%"
            print(f"晚報：{r['name']}判定依據 有雨時段 {wet}/{total}、濕度 {rh}")
        if r["lo"] is None or r["hi"] is None:
            out.append(f"{r['name']}：無資料")
            card["regions"].append({"name": r["name"], "temp": None})
            continue
        pops = [p for p in r["pops"] if p is not None]
        rain = f"雨最高 {max(pops)}%" if pops else "降雨機率無資料"
        short = f"（{r['count']}/{r['total']} 縣市）" if r["count"] < r["total"] else ""
        word = morning.phrase(r)
        out.append(f"{r['name']}：{r['lo']}–{r['hi']}°，{rain}，{word}{short}")
        card["regions"].append({"name": r["name"], "temp": f"{r['lo']}–{r['hi']}°",
                                "rain": f"雨{max(pops)}%" if pops else "雨無資料",
                                "word": word, "short": short})
    return out


def compose(fc, now, key, get, felt_doc=None, card=None):
    """回傳 (訊息, 竹東預報是否至少有一份)。card 給 dict 就同時填入畫圖用欄位（和文字同一次計算）。"""
    card = {} if card is None else card
    fc = fc or {}
    day = (now + timedelta(days=1)).date().isoformat()
    hourly, hnote = usable(fc.get("hourly"), now)
    weekly, wnote = usable(fc.get("weekly"), now)
    try:
        days = insights.daily_series(weekly) if weekly else []
    except Exception:
        days = []
    lines = [f"天氣晚報｜明天 {md(day)} 竹東{hnote}"]
    low = feel.lowest(felt_doc, day, 0, now)          # 和氣溫同一段：明天 0–23 時
    if low is not None and feel.redundant(felt_doc, day, 0, low[0], dict(_rows(hourly, "溫度", "Temperature", day))):
        low = None
    felt = None if low is None else feel.phrase(low, morning.taipei_lows_from(fc).get(day))
    card.update(day=day, note=hnote, wnote=wnote)
    lines += home_lines(hourly, day, felt, card)
    cold = cold_line(morning.taipei_lows_from(fc), day, card)
    if cold:
        lines.append(cold)
    seg = insights.cold_segment(fc.get("hourly"), now, day)
    lasting = seg[0] if seg else None
    card["lasting"] = lasting
    card["lasting_covers"] = bool(seg and seg[1])      # 不含明天就不搶主標，只放依據行
    if lasting:
        lines.append(f"低溫持續：{lasting}")
    cooling = insights.radiative_cooling(fc.get("hourly"), day, now)
    card["radiative"] = cooling
    if cooling:
        lines.append(cooling)
    lines.append(trend_line(days, day, card) + wnote)
    alert = alert_line(key, now, get, card)
    if alert:
        lines.append(alert)
    lines.append("")
    lines += region_lines(key, day, get, card)
    used = felt and any(felt in ln for ln in lines)
    card["source"] = "資料：中央氣象署" + ("；體感：Open-Meteo 模式（CC BY 4.0）" if used else "")
    lines.append(card["source"])
    judge_card(card, fc, hourly, days, day, felt_doc, now)
    return "\n".join(lines), bool(hourly or weekly)


def day_values(hourly, day):
    """明天 6–18 時的天氣現象清單、平均相對濕度（沒有就 None）。"""
    wx = [r.get("Weather") for r in (hourly or {}).get("天氣現象", [])
          if (r.get("t") or "").startswith(day) and 6 <= int(r["t"][11:13]) < 18 and r.get("Weather")]
    rh = [v for h, v in _rows(hourly, "相對濕度", "RelativeHumidity", day) if 6 <= h < 18]
    return wx, (sum(rh) / len(rh) if rh else None)


def judge_card(card, fc, hourly, days, day, felt_doc, now):
    """圖卡專用欄位（任務 20261228-01）：當天狀態、體感時段、之後兩天標籤。不影響文字版。"""
    wx, rh = day_values(hourly, day)
    card.update(wx=wx, rh=rh, taipei_low=morning.taipei_lows_from(fc).get(day))
    if verdict.hot(card):                  # 熱天看下午最高體感；抓不到整段不顯示
        top = feel.highest(felt_doc, day, now)
        card["felt_high"] = top
        card["card_felt"] = None if top is None else f"下午體感最高約 {top}°（模式估算）"
        card["felt_red"] = top is not None and top >= verdict.FELT_HOT
    else:
        card["felt_high"] = None
        card["card_felt"] = card.get("felt")
        card["felt_red"] = "嚴寒" in (card.get("felt") or "")
    by = {d.get("date"): d for d in days}
    later = (datetime.fromisoformat(day).date() + timedelta(days=2)).isoformat()
    card["outlook"] = verdict.outlook(by.get(day), by.get(later))
    card["card_source"] = "資料：中央氣象署" + ("；體感：Open-Meteo 模式（CC BY 4.0）" if card["card_felt"] else "")
    card["verdict"] = verdict.judge(card)
    print(verdict.log_line(card))


def record_today_high(datadir, state_path, now):
    """今天竹東預報高溫先記在晚報狀態檔：晚上的逐時預報只剩發布後的時段，屆時算不出今天高溫。
    只有預報還涵蓋到中午（含）以前時才更新。"""
    fc = morning.load(os.path.join(datadir, "forecast.json")) or {}
    sec = fc.get("hourly") or {}
    if not sec.get("ok") or sec.get("stale"):
        return
    temps = list(_rows(sec.get("data"), "溫度", "Temperature", now.date().isoformat()))
    if not temps or min(h for h, _ in temps) > 12 or max(h for h, _ in temps) < 15:
        return
    morning.dump(state_path, {**todays_state(state_path, now), "today_hi": max(v for _, v in temps)})


def summary(card):
    """圖卡旁的一行文字摘要（也是圖打不開時看得到的重點）。"""
    out = f"晚報 {md(card['day'])} 竹東" + (f" {card['temp']}" if card.get("temp") else "氣溫資料不齊")
    out += f"，{card['verdict']['head']}"
    if card.get("card_felt"):
        out += f"；{card['card_felt']}"
    alert = card["alert"]
    if alert["state"] == "active":
        out += f"；低溫特報{alert['color']}，{alert['home'].split('（')[0]}"
    elif alert["state"] != "none":            # 沒有特報不寫（Liu 12/29 19:3x）；抓不到仍寫「未確認」
        out += "；低溫特報未確認"
    return out + "。" + card.get("note", "")


def todays_state(state_path, now):
    today = now.date().isoformat()
    state = morning.load(state_path) or {}
    if state.get("date") != today:
        state = {"date": today, "sent": False, "tries": 0}
    return state


def due(state, now, mode):
    """這一輪要不要做晚報。"""
    if mode != "auto":
        return True
    if not START <= now.time() < END:
        return False
    if state.get("sent"):
        print("晚報：今晚已推播")
        return False
    if state.get("tries", 0) >= MAX_TRIES:
        print(f"晚報：今晚已失敗 {MAX_TRIES} 次，不再重試")
        return False
    return True


def prepare(datadir, state_path, env, now, get, card=None):
    """回傳要送的文字；這一輪不送回 None（preview 模式只印）。"""
    mode = env.get("EVENING_MODE") or "auto"
    state = todays_state(state_path, now)
    if not due(state, now, mode):
        return None
    if card is not None:
        card["today_hi"] = state.get("today_hi")
    text, has_home = compose(morning.load(os.path.join(datadir, "forecast.json")), now,
                             env.get("CWA_API_KEY", "").strip(), get,
                             feel.load(datadir), card)
    if card is not None:
        card["has_home"] = has_home
    if mode == "preview":
        print(text)
        return text
    if mode == "auto" and not has_home and now.time() < WAIT_UNTIL:
        print("晚報：竹東預報缺，下一輪再試")
        return None
    return text


def keep_cards(datadir, carddir):
    """網站資料夾每次部署都是新的：把保留的晚報圖放回去。"""
    if not os.path.isdir(carddir):
        return
    files = sorted(os.listdir(carddir))
    mains = [f for f in files if not f.endswith("-preview.jpg")]
    keep = set(mains[-KEEP:])
    keep |= {f.replace(".jpg", "-preview.jpg") for f in keep}
    os.makedirs(datadir, exist_ok=True)
    for f in files:
        if f in keep:
            shutil.copyfile(os.path.join(carddir, f), os.path.join(datadir, f))
        else:
            os.remove(os.path.join(carddir, f))


def half_size(src, dst):
    try:
        from PIL import Image
        with Image.open(src) as m:
            size = (m.width // 2, m.height // 2)
        return morning.make_preview(src, dst, size)
    except Exception:
        return False


def render(card, now, folder, name, draw):
    """畫圖＋LINE 預覽圖。任何失敗（缺 Pillow、缺字型、畫圖例外）回 None，改傳文字版。"""
    try:
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, name)
        draw(card, f"產圖 {now:%m/%d %H:%M}").save(path, "JPEG", quality=90)
        preview = name.replace(".jpg", "-preview.jpg")
        if not half_size(path, os.path.join(folder, preview)):
            preview = name                      # 縮圖出不來就沿用原圖
        return {"name": name, "preview": preview, "summary": summary(card)}
    except Exception as e:
        print("晚報：圖卡產生失敗，改傳文字版", type(e).__name__)
        return None


def build(datadir, state_path, carddir, pending_path, env, now, get=fetch.get, draw=eveningcard.draw):
    """部署前：組文字、產圖放進網站、寫待送檔。回傳是否有東西待送。"""
    pending = False
    try:
        try:
            record_today_high(datadir, state_path, now)
        except Exception as e:                  # 記不到只少升降判斷，不擋晚報
            print("晚報：今天高溫記錄失敗", type(e).__name__)
        card = {}
        text = prepare(datadir, state_path, env, now, get, card)
        mode = env.get("EVENING_MODE") or "auto"
        if text is not None and mode == "preview":      # 只確認畫得出來，不進保留區、不傳
            render(card, now, datadir, "evening-preview-card.jpg", draw)
        elif text is not None:
            image = (render(card, now, carddir, f"evening-{now:%Y%m%d-%H%M%S}.jpg", draw)
                     if card.get("has_home") else None)
            morning.dump(pending_path, {"date": now.date().isoformat(), "made": now.isoformat(),
                                        "text": text, "image": image})
            pending = True
    finally:
        keep_cards(datadir, carddir)
    return pending


def image_ready(url, opener=urllib.request.urlopen, sleep=time.sleep, clock_=time.monotonic):
    """部署後等圖片網址可讀；超過上限回 False。"""
    deadline = clock_() + IMAGE_WAIT
    while True:
        try:
            with opener(urllib.request.Request(url, method="HEAD"), timeout=IMAGE_EVERY) as r:
                if r.status == 200 and r.headers.get("Content-Type", "").startswith("image/"):
                    return True
        except Exception as e:
            print("晚報：圖片網址還讀不到", type(e).__name__)
        if clock_() + IMAGE_EVERY > deadline:
            return False
        sleep(IMAGE_EVERY)


def push_card(token, user, url, preview_url, text, retry_key, opener=urllib.request.urlopen):
    """圖＋摘要放同一個 push 請求。摘要在後，手機通知看得到文字。409＝早已受理。"""
    req = urllib.request.Request(
        notify.PUSH_URL, method="POST",
        data=json.dumps({"to": user, "messages": [
            {"type": "image", "originalContentUrl": url, "previewImageUrl": preview_url},
            {"type": "text", "text": text}]}).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}",
                 "X-Line-Retry-Key": retry_key})
    try:
        with opener(req, timeout=30) as r:
            return r.status == 200
    except urllib.error.HTTPError as e:
        if e.code == 409:
            return True
        print(f"晚報圖卡推播失敗 HTTP {e.code}")
    except Exception as e:
        print(f"晚報圖卡推播失敗 {type(e).__name__}")
    return False


def deliver(text, image, state_path, env, now, send, send_card, ready):
    """傳一次晚報：能傳圖就傳圖＋摘要，任何一步不成就傳文字版。回傳是否送出。"""
    mode = env.get("EVENING_MODE") or "auto"
    state = todays_state(state_path, now)
    token, user = env.get("LINE_TOKEN", "").strip(), env.get("LINE_USER_ID", "").strip()
    if not (token and user):
        print("晚報：缺少 LINE 設定，未傳送")
        return False
    # 排程：同一晚固定 retry key，狀態快取遺失或回應逾時也不會重複送達。
    # 圖卡失敗後的文字版沿用同一個 key：萬一圖卡其實已受理，LINE 回 409，不會送兩次。
    retry = str(uuid.uuid5(uuid.NAMESPACE_URL, "evening/" + now.date().isoformat())) if mode == "auto" else str(uuid.uuid4())
    ok, kind = False, "文字版"
    try:
        site = env.get("SITE_URL", "").strip().rstrip("/")
        if image and site and env.get("DEPLOYED") == "true":
            url = f"{site}/data/{image['name']}"
            if ready(url):
                ok = send_card(token, user, url, f"{site}/data/{image['preview']}", image["summary"], retry)
                kind = "圖卡" if ok else kind
    except Exception as e:
        print("晚報：圖卡傳送例外，改傳文字版", type(e).__name__)
    if not ok:
        ok = send(token, user, text, retry)
    state = {**state, "sent": bool(ok) or state.get("sent", False), "tries": state.get("tries", 0) + (0 if ok else 1)}
    if mode == "auto":                       # 手動試傳不佔當晚的排程那一次
        morning.dump(state_path, state)
    print(f"晚報已推播（{kind}）" if ok else f"晚報傳送失敗（第 {state['tries']} 次）")
    return bool(ok)


def run(datadir, state_path, env, now, get=fetch.get, send=notify.push):
    """純文字版（沒有待送檔時的退路）。回傳是否有推播。"""
    text = prepare(datadir, state_path, env, now, get)
    if text is None or (env.get("EVENING_MODE") or "auto") == "preview":
        return False
    return deliver(text, None, state_path, env, now, send, None, None)


def send_pending(datadir, state_path, pending_path, env, now, get=fetch.get, send=notify.push,
                 send_card=push_card, ready=image_ready):
    """部署後：傳待送的晚報。待送檔沒有（產製步驟掛掉或逾時）就照文字版流程重做。"""
    pending = morning.load(pending_path)
    if not pending or pending.get("date") != now.date().isoformat() or not pending.get("text"):
        return run(datadir, state_path, env, now, get=get, send=send)
    try:
        made = datetime.fromisoformat(pending["made"])
    except (KeyError, TypeError, ValueError):
        made = now
    # 時段用組內容當下判斷：部署拖過 21:00 仍要傳出去
    if not due(todays_state(state_path, made), made, env.get("EVENING_MODE") or "auto"):
        return False
    ok = deliver(pending["text"], pending.get("image"), state_path, env, now, send, send_card, ready)
    sec = (datetime.now(fetch.TPE) - made).total_seconds()
    print(f"晚報：組好內容到送出 {sec:.0f} 秒（改圖前是組好就送）")
    return ok


def main(argv, env=os.environ):
    now = datetime.now(fetch.TPE)
    if argv[0] == "build":
        pending = build(argv[1], argv[2], argv[3], argv[4], env, now)
        print(f"pending={'true' if pending else 'false'}")
        out = env.get("GITHUB_OUTPUT")
        if out:
            with open(out, "a", encoding="utf-8") as f:
                f.write(f"pending={'true' if pending else 'false'}\n")
    elif argv[0] == "send":
        send_pending(argv[1], argv[2], argv[3], env, now)


if __name__ == "__main__":
    main(sys.argv[1:])
