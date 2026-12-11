#!/usr/bin/env python3
"""0～3 小時雷達外推（原型）。

做法：取最近兩張雷達回波（相隔約 30 分鐘），用整片回波的平移量估出移動向量，
再把最新一張依該向量往前推，得到竹東未來 3 小時每 10 分鐘的回波與雨強。
限制：只會平移，不會生成、增強或消散對流；準確度未經驗證，每次執行會用歷史幀自我檢驗並印出。
"""
import json, math, os, urllib.error, urllib.request
from datetime import datetime, timedelta

BOX = (23.0, 26.0, 119.5, 122.5)     # 南、北、西、東；涵蓋北中部與外海
STRIDE = 2                            # 2x2 格取最大值，約 2.6 公里一格
KEEP = 12                             # 保留最近 12 張（約 2 小時）
LAG_MIN = 30                          # 估移動向量用的時間間隔
LEADS = list(range(10, 181, 10))      # 外推 10～180 分鐘
ECHO_DBZ = 15                         # 估移動向量時，算「有回波」的門檻
WET_DBZ = 20                          # 「會下雨」的回波門檻（與通知用的 30 dBZ 不同，僅供外推顯示）
MAX_SHIFT = 10                        # 30 分鐘內最多搜尋 ±10 格（約 ±26 公里，時速 52 公里）
REGION_KM = 75                        # 估移動向量只看竹東周邊這個範圍
POINT_CELLS = 2                       # 取竹東周邊 2 格內的最大值（約 5 公里）
KM_PER_DEG = 111.0


def window(g, dlat, dlon, box=BOX, stride=STRIDE):
    """把整片格點縮成固定範圍的小格點（取區塊最大值；缺值與 -99 都當 0 dBZ）。"""
    s, n, w, e = box
    step = g["res"] * stride
    lat0, lon0 = g["lat0"] + dlat, g["lon0"] + dlon
    ny, nx = int(round((n - s) / step)), int(round((e - w) / step))
    j0, i0 = math.ceil((s - lat0) / g["res"]), math.ceil((w - lon0) / g["res"])
    rows = []
    for b in range(ny):
        row = []
        for a in range(nx):
            best = 0.0
            for dj in range(stride):
                j = j0 + b * stride + dj
                if not 0 <= j < g["ny"]:
                    continue
                for di in range(stride):
                    i = i0 + a * stride + di
                    if 0 <= i < g["nx"]:
                        v = g["v"][j * g["nx"] + i]
                        if v > best:
                            best = v
            row.append(int(round(best)))
        rows.append(row)
    return {"time": g["time"], "lat0": round(lat0 + j0 * g["res"], 5), "lon0": round(lon0 + i0 * g["res"], 5),
            "step": round(step, 5), "nx": nx, "ny": ny, "v": rows}


def index_of(w, home):
    """竹東在小格點裡的 (i, j)。"""
    return (int(round((home[1] - w["lon0"]) / w["step"])), int(round((home[0] - w["lat0"]) / w["step"])))


def cell_km(w, home):
    """一格的 (東西, 南北) 公里數。"""
    return w["step"] * KM_PER_DEG * math.cos(math.radians(home[0])), w["step"] * KM_PER_DEG


def estimate_motion(a, b, home, lag_min=LAG_MIN):
    """回傳 b 相對 a 的平移 {dx, dy（格，東、北為正）, conf}；周邊沒有回波或搜尋失敗回 None。"""
    ci, cj = index_of(b, home)
    kx, ky = cell_km(b, home)
    hx, hy = int(REGION_KM / kx / 2), int(REGION_KM / ky / 2)
    xs = range(max(0, ci - hx), min(b["nx"], ci + hx + 1))
    ys = range(max(0, cj - hy), min(b["ny"], cj + hy + 1))
    if not xs or not ys:
        return None
    echo_b = sum(1 for j in ys for i in xs if b["v"][j][i] >= ECHO_DBZ)
    echo_a = sum(1 for j in ys for i in xs if a["v"][j][i] >= ECHO_DBZ)
    if echo_b < 20 or echo_a < 20:
        return None
    best, zero = None, None
    for dy in range(-MAX_SHIFT, MAX_SHIFT + 1):
        for dx in range(-MAX_SHIFT, MAX_SHIFT + 1):
            ssd, n = 0.0, 0
            for j in ys:
                sj = j - dy
                if not 0 <= sj < a["ny"]:
                    continue
                rb, ra = b["v"][j], a["v"][sj]
                for i in xs:
                    si = i - dx
                    if 0 <= si < a["nx"]:
                        d = rb[i] - ra[si]
                        ssd += d * d
                        n += 1
            if n < len(xs) * len(ys) / 2:
                continue
            score = ssd / n + 0.02 * (dx * dx + dy * dy)    # 輕微偏好小位移，避免雜訊
            if dx == 0 and dy == 0:
                zero = score
            if best is None or score < best[0]:
                best = (score, dx, dy)
    if best is None or zero is None:
        return None
    conf = 0.0 if zero <= 0 else max(0.0, min(1.0, 1 - best[0] / zero))
    return {"dx": best[1], "dy": best[2], "conf": round(conf, 2), "lag_min": lag_min}


def sample(b, x, y):
    """最近格取值；超出範圍當 0。"""
    i, j = int(round(x)), int(round(y))
    return b["v"][j][i] if 0 <= i < b["nx"] and 0 <= j < b["ny"] else 0


def advect(b, motion, lead_min):
    """整張外推：回傳新的小格點（v 為 lead_min 分鐘後的回波）。"""
    k = lead_min / motion["lag_min"]
    sx, sy = motion["dx"] * k, motion["dy"] * k
    rows = [[sample(b, i - sx, j - sy) for i in range(b["nx"])] for j in range(b["ny"])]
    return {**b, "v": rows}


def dbz_to_mmh(dbz):
    """Z=200R^1.6；10 dBZ 以下當 0；上限 100 mm/h。"""
    if dbz < 10:
        return 0.0
    return min(100.0, (10 ** (dbz / 10) / 200) ** 0.625)


# P2-1：雷達外推文字卡的資料 builder（純函式，不碰網路、不猜 QPESUMS 編號）。
# 輸入是 forecast() 的結果（nowcast.json 的內容），輸出是前端直接顯示的卡片，
# 或 None（沒有外推結果時前端自動隱藏卡片）。卡片永遠標明「雷達外推、非實測」。
_DIRS = ["北", "東北", "東", "東南", "南", "西南", "西", "西北"]


def motion_dir(u_kmh, v_kmh):
    """移動向量 (u 東、v 北，km/h) → 回波往哪個方向移動；幾乎不動回「原地」。"""
    speed = math.hypot(u_kmh or 0, v_kmh or 0)
    if speed < 1:
        return "原地"
    bearing = (math.degrees(math.atan2(u_kmh, v_kmh)) + 360) % 360
    return _DIRS[int((bearing + 22.5) // 45) % 8]


def build_card(result, fetched=None):
    """result: forecast()／run() 的結果 dict。回傳卡片 dict 或 None。"""
    if not result or not result.get("ok"):
        return None
    motion = result.get("motion") or {}
    u, v = motion.get("u_kmh") or 0, motion.get("v_kmh") or 0
    speed = motion.get("speed_kmh")
    if speed is None:
        speed = round(math.hypot(u, v), 1)
    acc1h, acc3h = result.get("acc1h"), result.get("acc3h")
    wet = result.get("wet_at")
    if wet is None:
        headline = "未來 3 小時竹東預計無明顯降雨"
    elif wet == 0:
        headline = "現在竹東已有降雨回波"
    else:
        headline = f"約 {wet} 分鐘後竹東可能開始有雨"
    direction = motion_dir(u, v)
    move = "回波幾乎不動" if direction == "原地" else f"回波以每小時約 {speed} 公里往{direction}移動"
    verify = result.get("verify") or {}
    csi = verify.get("csi20")
    detail = (f"0–1 小時累積約 {acc1h} mm、0–3 小時約 {acc3h} mm。{move}"
              f"（移動估計信心 {motion.get('conf')}）。"
              + (f"自我檢驗：1 小時外推 CSI {csi}（20 dBZ）。" if csi is not None else ""))
    return {"label": "雷達外推、非實測", "time": result.get("time"), "fetched": fetched,
            "acc1h_mm": acc1h, "acc3h_mm": acc3h, "wet_at_min": wet,
            "motion_kmh": speed, "motion_dir": direction, "motion_conf": motion.get("conf"),
            "headline": headline, "detail": detail,
            "verify_csi20": csi, "verify_csi30": verify.get("csi30")}


def point_dbz(b, home, sx=0.0, sy=0.0):
    ci, cj = index_of(b, home)
    best = 0
    for dj in range(-POINT_CELLS, POINT_CELLS + 1):
        for di in range(-POINT_CELLS, POINT_CELLS + 1):
            if di * di + dj * dj <= POINT_CELLS ** 2:
                best = max(best, sample(b, ci + di - sx, cj + dj - sy))
    return best


def forecast(b, motion, home, leads=LEADS):
    """竹東的外推時間序列與摘要。"""
    series = [{"min": 0, "dbz": point_dbz(b, home), "mmh": round(dbz_to_mmh(point_dbz(b, home)), 1)}]
    for m in leads:
        k = m / motion["lag_min"]
        d = point_dbz(b, home, motion["dx"] * k, motion["dy"] * k)
        series.append({"min": m, "dbz": d, "mmh": round(dbz_to_mmh(d), 1)})
    wet = next((s["min"] for s in series if s["dbz"] >= WET_DBZ), None)
    acc = lambda until: round(sum(s["mmh"] * 10 / 60 for s in series if 0 < s["min"] <= until), 1)
    kx, ky = cell_km(b, home)
    u = motion["dx"] * kx / motion["lag_min"] * 60
    v = motion["dy"] * ky / motion["lag_min"] * 60
    return {"time": b["time"], "motion": {"u_kmh": round(u, 1), "v_kmh": round(v, 1),
                                          "speed_kmh": round(math.hypot(u, v), 1), "conf": motion["conf"]},
            "series": series, "wet_at": wet, "acc1h": acc(60), "acc3h": acc(180)}


def csi_counts(pred, actual, thr):
    """CSI 的原始計數 {hit, miss, fa}；累積多輪時要用計數加總，不能平均每輪的比值。"""
    hit = miss = fa = 0
    for rp, ra in zip(pred["v"], actual["v"]):
        for p, a in zip(rp, ra):
            if a >= thr and p >= thr:
                hit += 1
            elif a >= thr:
                miss += 1
            elif p >= thr:
                fa += 1
    return {"hit": hit, "miss": miss, "fa": fa}


def csi(pred, actual, thr):
    """臨界成功指數：命中 /（命中＋漏報＋誤報）；兩邊都沒有回波時回 None。"""
    c = csi_counts(pred, actual, thr)
    total = c["hit"] + c["miss"] + c["fa"]
    return None if total == 0 else round(c["hit"] / total, 2)


def _t(w):
    return datetime.fromisoformat(w["time"])


def nearest(frames, when, tol_min=4):
    best = min(frames, key=lambda w: abs((_t(w) - when).total_seconds()), default=None)
    return best if best and abs((_t(best) - when).total_seconds()) <= tol_min * 60 else None


def verify(frames, home, lead_min=60):
    """用歷史幀自我檢驗：以 lead_min 分鐘前的外推，對照最新一張實況。回傳 None 表示資料不夠。"""
    if len(frames) < 3:
        return None
    now = max(frames, key=_t)
    base = nearest(frames, _t(now) - timedelta(minutes=lead_min))
    old = nearest(frames, _t(now) - timedelta(minutes=lead_min + LAG_MIN))
    if not base or not old or base is now:
        return None
    m = estimate_motion(old, base, home)
    if m is None:
        return None
    pred = advect(base, m, lead_min)
    out = {"lead_min": lead_min, "time": now["time"]}
    for thr in (WET_DBZ, 30):
        out[f"csi{thr}"] = csi(pred, now, thr)
        out[f"persist{thr}"] = csi(base, now, thr)          # 不動的對照組：外推要贏過它才有意義
        out[f"counts{thr}"] = csi_counts(pred, now, thr)
        out[f"pcounts{thr}"] = csi_counts(base, now, thr)
    return out


def load_frames(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return [w for w in data if isinstance(w, dict) and "v" in w]
    except (OSError, ValueError):
        return []


def save_frames(path, frames):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(frames, f, separators=(",", ":"))


# ---------- 外推分數累積（真實降雨命中率） ----------
# 以前 verify() 每輪算完就丟，只剩 nowcast.json 裡最新一筆，無法累積成命中率。
# 現在把每輪的自我檢驗計數與竹東點預測存下來，之後用實際雷達幀評分：
#   verify[]：1 小時外推 vs 實況的 CSI 原始計數（外推與「不動」對照組），保留 14 天。
#   preds[] ：每輪竹東點預測（各 lead 的 dBZ），lead 到期後用當時雷達幀評 hit/miss/fa/cn。
# 注意：點評分對照的是雷達回波（>=20 dBZ），不是雨量站；雨量站對照的是通知準確度（accuracy.py）。
SCORE_LEADS = (30, 60, 120, 180)
SCORE_KEEP = timedelta(days=14)
PRED_KEEP = timedelta(days=3)


def _empty_score():
    return {"since": None, "verify": [], "preds": [],
            "point": {str(m): {"hit": 0, "miss": 0, "fa": 0, "cn": 0, "expired": 0} for m in SCORE_LEADS}}


def update_score(log, result, frames, home, now=None):
    """把這輪的 verify 與點預測併入分數紀錄，並評分已到期的舊預測。回傳新紀錄（不改輸入）。"""
    log = json.loads(json.dumps(log)) if log else _empty_score()
    for k, v in _empty_score().items():
        log.setdefault(k, v)
    ref = now or (frames and _t(max(frames, key=_t))) or None
    if result and result.get("verify"):
        v = result["verify"]
        if not any(x.get("time") == v.get("time") for x in log["verify"]):
            log["verify"].append(v)
    if result and result.get("ok") and result.get("series"):
        if not any(x.get("t") == result.get("time") for x in log["preds"]):
            by_min = {s["min"]: s["dbz"] for s in result["series"]}
            log["preds"].append({"t": result["time"], "wet_at": result.get("wet_at"),
                                 "acc1h": result.get("acc1h"), "acc3h": result.get("acc3h"),
                                 "dbz": {str(m): by_min.get(m) for m in SCORE_LEADS}, "scored": []})
    # 評分到期預測：找 valid time 前後 6 分鐘內的雷達幀當實況
    for pred in log["preds"]:
        base = datetime.fromisoformat(pred["t"])
        for m in SCORE_LEADS:
            if m in pred["scored"] or str(m) in pred["scored"]:
                continue
            valid = base + timedelta(minutes=m)
            frame = nearest(frames, valid, tol_min=6) if frames else None
            if frame is not None and _t(frame) > base:
                actual_wet = point_dbz(frame, home) >= WET_DBZ
                pred_dbz = (pred.get("dbz") or {}).get(str(m))
                if pred_dbz is None:
                    continue
                pred_wet = pred_dbz >= WET_DBZ
                key = "hit" if pred_wet and actual_wet else "miss" if actual_wet else "fa" if pred_wet else "cn"
                log["point"][str(m)][key] += 1
                pred["scored"].append(m)
            elif ref and ref > valid + timedelta(minutes=60):
                log["point"][str(m)]["expired"] += 1     # 排程中斷太久，實況幀已不在保留範圍
                pred["scored"].append(m)
    if ref:
        log["verify"] = [v for v in log["verify"]
                         if ref - datetime.fromisoformat(v["time"]) <= SCORE_KEEP]
        log["preds"] = [x for x in log["preds"]
                        if ref - datetime.fromisoformat(x["t"]) <= PRED_KEEP]
        if not log["since"]:
            log["since"] = ref.isoformat(timespec="seconds")
    return log


def summarize_score(log):
    """累積分數摘要：CSI 用計數加總；點評分給命中率（POD）與誤報率（FAR）。"""
    if not log:
        return None
    out = {"since": log.get("since"), "verify_n": len(log.get("verify") or []), "point": {}}
    for thr in (WET_DBZ, 30):
        for name, field in ((f"csi{thr}", f"counts{thr}"), (f"persist{thr}", f"pcounts{thr}")):
            tot = {"hit": 0, "miss": 0, "fa": 0}
            for v in log.get("verify") or []:
                c = v.get(field) or {}
                for k in tot:
                    tot[k] += c.get(k, 0)
            denom = tot["hit"] + tot["miss"] + tot["fa"]
            out[name] = round(tot["hit"] / denom, 3) if denom else None
            out[name + "_counts"] = tot
    for m in SCORE_LEADS:
        c = (log.get("point") or {}).get(str(m)) or {"hit": 0, "miss": 0, "fa": 0, "cn": 0, "expired": 0}
        out["point"][str(m)] = {**c,
                                "pod": round(c["hit"] / (c["hit"] + c["miss"]), 3) if c["hit"] + c["miss"] else None,
                                "far": round(c["fa"] / (c["hit"] + c["fa"]), 3) if c["hit"] + c["fa"] else None}
    return out


def load_score(path, site_url=None, opener=urllib.request.urlopen):
    """先讀快取檔；沒有就從已部署網站撿回 nowcast-score.json（與 accuracy.load 同做法）。
    網站讀取出錯（非 404）時丟例外，避免用空紀錄蓋掉舊的。"""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        pass
    if not site_url:
        return None
    try:
        with opener(site_url.rstrip("/") + "/data/nowcast-score.json", timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise



def run(g, dlat, dlon, state_path, out_path, home, now=None, score_path=None, site_url=None):
    """主流程：更新歷史幀、估移動、外推、自我檢驗，寫出 out_path。回傳結果或 None。"""
    cur = window(g, dlat, dlon)
    frames = {w["time"]: w for w in load_frames(state_path)}
    frames[cur["time"]] = cur
    kept = sorted(frames.values(), key=_t)[-KEEP:]
    save_frames(state_path, kept)
    old = nearest([w for w in kept if w is not cur], _t(cur) - timedelta(minutes=LAG_MIN))
    motion = estimate_motion(old, cur, home) if old else None
    result = {"time": cur["time"], "ok": motion is not None}
    if motion is None:
        result["reason"] = "沒有可比對的前一張" if old is None else "竹東周邊回波太少，無法估移動"
    else:
        result.update(forecast(cur, motion, home))
    check = verify(kept, home)
    if check:
        result["verify"] = check
    result["frames"] = len(kept)
    if score_path:
        try:
            log = update_score(load_score(score_path, site_url), result, kept, home, now)
            with open(score_path, "w", encoding="utf-8") as f:
                json.dump(log, f, ensure_ascii=False, separators=(",", ":"))
            result["score"] = summarize_score(log)
            if out_path:      # 發布一份到網站：快取被清掉時下一輪能撿回，也方便直接看
                with open(os.path.join(os.path.dirname(out_path) or ".", "nowcast-score.json"),
                          "w", encoding="utf-8") as f:
                    json.dump(log, f, ensure_ascii=False, separators=(",", ":"))
        except Exception as e:   # 分數紀錄失敗不能擋外推與部署
            print("外推分數紀錄失敗", type(e).__name__)
    # P2-1：外推結果一併附上文字卡（build_card）；沒有外推結果時 card 為 None，
    # 前端讀到就自動隱藏卡片，不顯示「無資料」佔位。
    result["card"] = build_card(result, fetched=now.isoformat(timespec="seconds") if now else None)
    if out_path:
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, separators=(",", ":"))
    print("極短時外推", {k: v for k, v in result.items() if k != "series"})
    return result
