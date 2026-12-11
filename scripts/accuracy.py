"""通知準確度紀錄：用竹東 5 公里內的雨量站（任一站有雨就算）對照「1 小時內有沒有下雨」。

alerts[].result：hit 有下雨／false 沒下雨／raining 通知時已在下／unknown 缺資料／None 等待中
alerts[].result10：同上，但用 10 公里內雨量站驗證（與通知範圍相同）。
  result（5 公里）回答「家裡有沒有下」，result10 回答「通知範圍內有沒有下」；
  兩者對照可分辨「雨下在附近沒下到家」與「完全誤報」，不用為了統計去改通知範圍。
misses[]：沒有事先通知就開始下的雨（5 公里）
"""
import hashlib, json, os, urllib.error, urllib.request
from datetime import datetime, timedelta

from notify import DRY_RESET

STATION_KM = 5
NOTIFY_KM = 10          # 與 radar.RADIUS_KM 相同，result10 用
KEEP = timedelta(days=90)
MIN = timedelta(minutes=1)


def wet(v):
    return v == "T" or (isinstance(v, (int, float)) and v > 0)


def sample(obs, km=STATION_KM):
    """竹東 STATION_KM 公里內所有雨量站合併判斷：任一站有雨就算有雨。
    沒雨要「所有站都有資料且都沒雨」才算；有站缺值又沒看到雨，就當沒資料（回 None）。"""
    sec = (obs or {}).get("rain") or {}
    near = [s for s in sec.get("data") or [] if s["km"] <= km]
    if not near:
        return None
    ok = [s for s in near if s.get("time") and s.get("m10") is not None and s.get("h1") is not None]
    if not ok:
        return None
    latest = max(datetime.fromisoformat(s["time"]) for s in ok)
    ok = [s for s in ok if datetime.fromisoformat(s["time"]) == latest]   # 只用同一個觀測時間的站
    m10 = any(wet(s["m10"]) for s in ok)
    h1 = any(wet(s["h1"]) for s in ok)
    if len(ok) < len(near) and not m10:
        return None                                   # 有站缺值或過舊：不能確定「沒雨」；h1 有雨也無法確定 10 分鐘內有沒有
    names = sorted(near, key=lambda s: s["km"])
    wet_names = [s["name"] for s in sorted(ok, key=lambda s: s["km"]) if wet(s["m10"]) or wet(s["h1"])]
    return {"time": latest, "m10": m10, "h1": h1,
            "name": "、".join(wet_names or [s["name"] for s in names]),
            "names": "、".join(s["name"] for s in names)}


def subtract(span, dry):
    """span=(起,迄) 扣掉已知沒雨的時段後，剩下的時段。"""
    left = [span]
    for c, d in dry:
        left = [p for a, b in left for p in ((a, min(b, c)), (max(a, d), b)) if p[0] < p[1]]
    return left


def update(log, now, alert, smp, smp10=None):
    """alert：這次符合通知條件時的 {key,dbz,mm,pushed}，否則 None。回傳新紀錄。"""
    iso = lambda t: t.isoformat(timespec="seconds")
    at = datetime.fromisoformat
    log = json.loads(json.dumps(log)) if log else {}
    log = {"since": iso(now), "alerts": [], "misses": [], "dry": [], "dry10": [],
           "last_wet": None, "last_seen": None, **log}
    if smp and (now - smp["time"] > 90 * MIN):
        smp = None                                    # 太舊的觀測不能用
    if smp10 and (now - smp10["time"] > 90 * MIN):
        smp10 = None

    if alert:
        old = next((a for a in log["alerts"] if a["key"] == alert["key"]), None)
        if old:
            old["pushed"] = old["pushed"] or alert["pushed"]
        else:
            raining = bool(smp and smp["m10"] and now - smp["time"] <= 20 * MIN)
            raining10 = bool(smp10 and smp10["m10"] and now - smp10["time"] <= 20 * MIN)
            log["alerts"].append({**alert, "t": iso(now), "result": "raining" if raining else None,
                                  "result10": "raining" if raining10 else None})

    # 已知沒雨的時段；每筆雨量代表「觀測時間往前 10 分鐘或 1 小時」
    def spans(sample_, dry_key):
        dry_ = [(at(x), at(y)) for x, y in log[dry_key] if now - at(y) <= timedelta(hours=4)]
        rained_ = []
        if sample_:
            t = sample_["time"]
            for is_wet, span in ((sample_["m10"], 10 * MIN), (sample_["h1"], 60 * MIN)):
                if is_wet:
                    rained_.append((t - span, t))
                else:
                    dry_.append((t - span, t))
        log[dry_key] = [[iso(x), iso(y)] for x, y in sorted(set(dry_))]
        return dry_, rained_

    def score(field, dry_, rained_, sample_):
        for a in log["alerts"]:
            if a.get(field):
                continue
            t0 = at(a["t"])
            t1 = t0 + 60 * MIN
            for span in rained_:
                left = subtract(span, dry_)
                if left and all(t0 <= x and y <= t1 for x, y in left):   # 雨一定落在通知後 1 小時內
                    a[field] = "hit"
            if not a.get(field) and not subtract((t0, t1), dry_):
                a[field] = "false"                  # 整個 1 小時都確認沒雨
            if not a.get(field) and ((sample_ and sample_["time"] >= t1 + 10 * MIN)
                                     or now - t0 > timedelta(hours=3)):
                a[field] = "unknown"

    dry, rained = spans(smp, "dry")
    score("result", dry, rained, smp)
    if smp10 is not None or log["dry10"]:
        dry10, rained10 = spans(smp10, "dry10")
        score("result10", dry10, rained10, smp10)

    if smp and (not log["last_seen"] or smp["time"] > at(log["last_seen"])):
        t = smp["time"]
        last_wet = at(log["last_wet"]) if log["last_wet"] else None
        # 「過去 1 小時有雨」若可由上一次下雨解釋，就不算新的雨
        raining = smp["m10"] or (smp["h1"] and not (last_wet and t - last_wet <= 60 * MIN))
        # 扣掉已知沒雨的時段後，這次的雨可能落在哪裡
        left = [(t - 10 * MIN, t)] if smp["m10"] else (subtract((t - 60 * MIN, t), dry) if smp["h1"] else [])
        if raining and left:
            watched = log["last_seen"] and t - at(log["last_seen"]) <= 60 * MIN
            # 用最早可能的起雨時間算間隔，確定乾滿 2 小時才算新的一場
            if watched and (not last_wet or left[0][0] - last_wet >= DRY_RESET):
                warned = any(a["result"] != "raining" and 0 * MIN <= t - at(a["t"])
                             <= (120 if a["result"] == "hit" else 70) * MIN for a in log["alerts"])
                if not warned:
                    log["misses"].append({"t": iso(t), "station": smp["name"]})
        if left:      # 取最晚可能的下雨時間（寧可少算漏報）
            end = left[-1][1]
            log["last_wet"] = iso(max(end, last_wet) if last_wet else end)
        log["last_seen"] = iso(t)
        log["station"] = smp.get("names", smp["name"])

    for k in ("alerts", "misses"):
        log[k] = [x for x in log[k] if now - at(x["t"]) <= KEEP]
    return log


def key_of(retry_key):
    return hashlib.sha256(retry_key.encode()).hexdigest()[:12]


def load(path, site_url, opener=urllib.request.urlopen):
    """先讀快取檔；沒有就從已部署的網站撿回。網站讀取出錯（非 404）時丟例外，避免用空紀錄蓋掉舊的。"""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        pass
    if not site_url:
        return None
    try:
        with opener(site_url + "data/accuracy.json", timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def run(outdir, path, site_url, now, alert):
    try:
        with open(os.path.join(outdir, "obs.json"), encoding="utf-8") as f:
            obs = json.load(f)
        smp, smp10 = sample(obs), sample(obs, NOTIFY_KM)
    except (OSError, ValueError):
        smp = smp10 = None
    log = update(load(path, site_url), now, alert, smp, smp10)
    os.makedirs(outdir, exist_ok=True)
    for p in (path, os.path.join(outdir, "accuracy.json")):
        with open(p, "w", encoding="utf-8") as f:
            json.dump(log, f, ensure_ascii=False, separators=(",", ":"))
