#!/usr/bin/env python3
"""大雨雨帶提醒：全台雷達粗格點裡，北到中各縣市有沒有「較旺盛的雨帶」（強回波）。
縣市用代表點（鄉鎮中心）就近分派，不是精確邊界；離任何代表點超過 MAX_KM 的格子（海上、深山）不算。
用法由 radar.py 呼叫；狀態檔 heavy-state.json（與快下雨通知分開）。"""
import json, math, uuid
from datetime import datetime, timedelta

DBZ_MIN = 40            # 強回波門檻（約每小時 10 毫米上下，Marshall–Palmer 估算）
MIN_CELLS = 3           # 同一縣市至少幾格（每格約 5 公里）達門檻才算
MAX_KM = 8              # 格子離最近代表點超過這個距離就不歸任何縣市
EVENT_GAP = timedelta(hours=3)   # 北到中都沒有強雨帶滿 3 小時，才算新的一波
DAILY_CAP = 4

# 通知的縣市（順序＝訊息順序）→ 代表點
TARGET = {
    "基隆": [(25.128, 121.741), (25.108, 121.70)],
    "台北": [(25.033, 121.565), (25.08, 121.52), (25.00, 121.55)],
    "新北": [(25.012, 121.463), (25.168, 121.44), (24.934, 121.369), (25.109, 121.80),
             (24.968, 121.54), (25.078, 121.39), (24.865, 121.55)],
    "桃園": [(24.994, 121.30), (24.965, 121.225), (24.88, 121.29), (25.035, 121.08),
             (24.82, 121.35), (24.91, 121.15)],
    "新竹": [(24.839, 121.004), (24.805, 120.97), (24.736, 121.09), (24.79, 121.18),
             (24.70, 121.20), (24.63, 121.12), (24.87, 120.99)],
    "苗栗": [(24.56, 120.82), (24.69, 120.88), (24.49, 120.68), (24.44, 120.65), (24.42, 120.865),
             (24.31, 120.83), (24.41, 120.77), (24.60, 121.00), (24.45, 121.03)],
    "台中": [(24.15, 120.67), (24.25, 120.72), (24.35, 120.62), (24.27, 120.58), (24.26, 120.83),
             (24.18, 121.0), (24.10, 120.68), (24.25, 120.53), (24.12, 120.72)],
}
# 其他縣市的代表點：只用來「搶走」不屬於上面縣市的格子，避免誤算
OTHER = [(24.75, 121.75), (24.5, 121.5), (23.98, 121.6), (23.9, 120.69), (24.07, 120.54),
         (23.7, 120.43), (24.0, 120.95), (23.5, 120.5)]


def km(lat1, lon1, lat2, lon2):
    return math.hypot((lat1 - lat2) * 111.0, (lon1 - lon2) * 111.0 * math.cos(math.radians((lat1 + lat2) / 2)))


def county_of(lat, lon):
    """最近代表點所屬的通知縣市；最近的是其他縣市、或離太遠就回 None。"""
    best, name = MAX_KM, None
    for c, pts in TARGET.items():
        for la, lo in pts:
            d = km(lat, lon, la, lo)
            if d < best:
                best, name = d, c
    for la, lo in OTHER:
        if km(lat, lon, la, lo) < best:
            return None
    return name


def analyze(coarse):
    """coarse：radar.coarse_section 的結果。回傳 ({縣市: 強回波格數}, 最大 dBZ 或 None)。"""
    nx, ny, step = coarse["nx"], coarse["ny"], coarse["res"]
    counts, top = {}, None
    for b in range(ny):
        for a in range(nx):
            v = coarse["v"][b * nx + a]
            if v is None or v < DBZ_MIN:
                continue
            c = county_of(coarse["lat0"] + b * step, coarse["lon0"] + a * step)
            if c:
                counts[c] = counts.get(c, 0) + 1
                top = v if top is None else max(top, v)
    return counts, top


def hit_counties(counts):
    return [c for c in TARGET if counts.get(c, 0) >= MIN_CELLS]


def decide(state, now, hits):
    """回傳 (是否推播, 新狀態)。一波雨帶推一次；北到中都沒有強雨帶滿 EVENT_GAP 才算新的一波。"""
    s = {"last_hit": None, "handled": False, "day": None, "count": 0, **(state or {})}
    today = now.date().isoformat()
    if s["day"] != today:
        s["day"], s["count"] = today, 0
    if not hits:
        return False, s
    if not s["last_hit"] or now - datetime.fromisoformat(s["last_hit"]) >= EVENT_GAP:
        s["handled"] = False
        s["retry_key"] = str(uuid.uuid4())      # 同一波重送用同一個 key，LINE 不會重複送
    s["last_hit"] = now.isoformat(timespec="seconds")
    if s["handled"]:
        return False, s
    if s["count"] >= DAILY_CAP:
        s["handled"] = True
        return False, s
    return True, s


def sent(state):
    return {**state, "handled": True, "count": state["count"] + 1}


def message(now, hits, top):
    return (f"大雨雨帶提醒 ⚠️（{now:%m/%d %H:%M}）\n"
            f"雷達顯示發展較旺盛的雨帶正在通過「{'、'.join(hits)}」，最大回波 {top:.0f} dBZ，留意間歇大雨。")


def run(coarse, state_path, env, now, push):
    """回傳 True 表示有推播。coarse 缺資料時不動狀態。"""
    try:
        with open(state_path, encoding="utf-8") as f:
            state = json.load(f)
    except (OSError, ValueError):
        state = None
    counts, top = analyze(coarse)
    hits = hit_counties(counts)
    go, state = decide(state, now, hits)
    print(f"大雨雨帶判斷 各縣市強回波格數={counts} 最大={top} 通知={go}（門檻 {DBZ_MIN} dBZ／{MIN_CELLS} 格）")
    pushed = False
    token, user = env.get("LINE_TOKEN", "").strip(), env.get("LINE_USER_ID", "").strip()
    if go and token and user:
        if push(token, user, message(now, hits, top), state["retry_key"]):
            state, pushed = sent(state), True
            print("大雨雨帶已推播")
    elif go:
        print("符合通知條件，但 LINE secrets 未設定")
    with open(state_path, "w", encoding="utf-8") as f:
        json.dump(state, f)
    return pushed
