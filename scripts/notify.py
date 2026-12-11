#!/usr/bin/env python3
"""快下雨通知：判斷規則＋LINE 推播。金鑰只讀環境變數。"""
import json, os, sys, urllib.error, urllib.request, uuid
from datetime import datetime, timedelta

DBZ_MIN = 30            # 10 公里內最大回波
MM_MIN = 3.0            # 10 公里內 1 小時預報最大雨量（對應 30 dBZ 的估計值）
DBZ_CONFIRM = 15        # 預報雨量達標時，雷達至少要有這個回波才通知（雷達抓不到時只看預報）
DRY_RESET = timedelta(hours=2)      # 準確度統計用：判定「新的一場雨／漏報」
NEW_GAP = timedelta(minutes=30)     # 通知用：雨停超過這麼久再下，就當新的一場再通知
ESC_STEP = 5                        # 同一場雨回波比上次通知再強這麼多 dBZ，才再通知一次（雨勢變強）
REMIND_AFTER = timedelta(hours=3)   # 同一場雨壓制上限：距上次通知滿這麼久還達標，就重新提醒一次
                                    # （2026-12-11 06:27 漏報教訓：00:11 通知後條件斷斷續續達標，
                                    #  last_wet 一直被刷新，同一場雨判定永遠不重置，06:27 的雨被壓掉，
                                    #  直到 07:11 回波 46.5 dBZ 變強才再通知）
DAILY_CAP = 6
PUSH_URL = "https://api.line.me/v2/bot/message/push"
NTFY_URL = "https://ntfy.sh/"


def decide(state, now, dbz, mm):
    """回傳 (是否要推播, 新狀態)。dbz / mm 為 None 表示抓不到。now 需含 +08:00。
    推播成功後呼叫 sent()；失敗就存回傳的狀態，下一輪會再試。
    狀態裡的 decision 記錄這次判斷的理由（供日誌查漏報，不必等下次再猜）。"""
    s = {"last_wet": None, "handled": False, "day": None, "count": 0, "level": None, "escalate": False,
         "last_notify": None, **(state or {})}
    today = now.date().isoformat()
    if s["day"] != today:
        s["day"], s["count"] = today, 0
    radar_wet = dbz is not None and dbz >= DBZ_MIN
    qpf_wet = mm is not None and mm >= MM_MIN and (dbz is None or dbz >= DBZ_CONFIRM)
    wet = radar_wet or qpf_wet
    dec = {"t": now.isoformat(timespec="seconds"), "dbz": dbz, "mm": mm, "wet": wet,
           "radar_wet": radar_wet, "qpf_wet": qpf_wet, "reason": None}
    s["decision"] = dec
    if not wet:
        dec["reason"] = "資料缺失，無法判斷" if dbz is None and mm is None else "未達門檻"
        return False, s
    gap = None if not s["last_wet"] else now - datetime.fromisoformat(s["last_wet"])
    dec["gap_min"] = None if gap is None else round(gap.total_seconds() / 60)
    if gap is None or gap >= NEW_GAP:
        s["handled"], s["level"], s["escalate"] = False, None, False   # 新的一場雨
        s["retry_key"] = str(uuid.uuid4())
        dec["reason"] = "新的一場雨"
    elif s["handled"]:
        # 同一場雨的壓制要有上限：距上次通知滿 REMIND_AFTER 還達標，重新提醒。
        # 舊狀態沒有 last_notify 時，以這次達標時間起算（最多再壓 REMIND_AFTER）。
        last_notify = s.get("last_notify")
        if not last_notify:
            s["last_notify"] = now.isoformat(timespec="seconds")
        elif now - datetime.fromisoformat(last_notify) >= REMIND_AFTER:
            s["handled"], s["level"], s["escalate"] = False, None, False
            s["retry_key"] = str(uuid.uuid4())
            dec["reason"] = f"同一場雨已壓制滿 {REMIND_AFTER.total_seconds() / 3600:g} 小時，重新提醒"
    s["last_wet"] = now.isoformat(timespec="seconds")
    if s["handled"]:
        # 同一場雨變強：回波比上次通知時再高 ESC_STEP dBZ 才再通知（雷達沒資料就不判斷）
        if dbz is None or s["level"] is None or dbz < s["level"] + ESC_STEP or s["count"] >= DAILY_CAP:
            dec["reason"] = ("今日已達通知上限" if s["count"] >= DAILY_CAP else
                             "同一場雨已通知，回波未再強 " f"{ESC_STEP} dBZ")
            return False, s
        if not s["escalate"] or s.get("esc_dbz") != dbz:
            s["retry_key"] = str(uuid.uuid4())
        s["escalate"], s["esc_dbz"] = True, dbz
        dec["reason"] = "同一場雨雨勢變強"
        return True, s
    if s["count"] >= DAILY_CAP:
        s["handled"] = True             # 超過上限：這場雨放棄，跨日後不補發
        dec["reason"] = "今日已達通知上限"
        return False, s
    s["esc_dbz"] = dbz
    if dec["reason"] is None:
        dec["reason"] = "達標通知（同一場雨上次推播未成功，重試）"
    return True, s


def sent(state, now=None):
    lvl = state.get("esc_dbz")
    if lvl is None:
        lvl = state.get("level")
    when = now.isoformat(timespec="seconds") if now else (state.get("decision") or {}).get("t")
    return {**state, "handled": True, "count": state["count"] + 1, "level": lvl,
            "escalate": False, "last_notify": when}


def message(now, dbz, mm, escalate=False):
    head = "雨勢變強" if escalate else "快下雨了"
    lines = [f"{head}｜竹東 10 公里內（{now:%m/%d %H:%M}）"]
    if dbz is not None and dbz >= DBZ_MIN:
        lines.append(f"雷達回波最大 {dbz:.0f} dBZ")
    if mm is not None and mm >= MM_MIN:
        lines.append(f"1 小時預報最大 {mm:.1f} mm")
    return "\n".join(lines)


def push(token, user_id, text, retry_key, opener=urllib.request.urlopen):
    """成功回 True。同一場雨重送用同一個 retry_key，LINE 回 409 表示早已受理。錯誤只印狀態碼。"""
    req = urllib.request.Request(
        PUSH_URL, method="POST",
        data=json.dumps({"to": user_id, "messages": [{"type": "text", "text": text}]}).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}",
                 "X-Line-Retry-Key": retry_key})
    try:
        with opener(req, timeout=30) as r:
            return r.status == 200
    except urllib.error.HTTPError as e:
        if e.code == 409:
            return True
        print(f"LINE 推播失敗 HTTP {e.code}")
    except Exception as e:
        print(f"LINE 推播失敗 {type(e).__name__}")
    return False


def push_ntfy(topic, text, click=None, opener=urllib.request.urlopen):
    """ntfy 文字推播（JSON 發佈，中文與表情符號都安全）。成功回 True。主題名稱等同密碼，錯誤訊息不印它。
    第一行當標題、其餘當內文。"""
    title, _, body = text.partition("\n")
    msg = {"topic": topic, "title": title, "message": body or title}
    if click:
        msg["click"] = click
    req = urllib.request.Request(NTFY_URL, method="POST", data=json.dumps(msg).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    try:
        with opener(req, timeout=30) as r:
            return r.status == 200
    except urllib.error.HTTPError as e:
        print(f"ntfy 推播失敗 HTTP {e.code}")
    except Exception as e:
        print(f"ntfy 推播失敗 {type(e).__name__}")
    return False


def can_send(env):
    """有設定 ntfy 或 LINE 任一個就能送文字通知。"""
    return bool(env.get("NTFY_TOPIC", "").strip() or (env.get("LINE_TOKEN", "").strip() and env.get("LINE_USER_ID", "").strip()))


def send(env, text, retry_key, line=push, ntfy=push_ntfy):
    """文字通知：先走 ntfy（不佔 LINE 每月則數）；ntfy 沒設定或失敗，才用 LINE 補。成功回 True。"""
    topic = env.get("NTFY_TOPIC", "").strip()
    token, user = env.get("LINE_TOKEN", "").strip(), env.get("LINE_USER_ID", "").strip()
    if topic:
        if ntfy(topic, text, click=env.get("SITE_URL", "").strip() or None):
            return True
        print("ntfy 失敗，改用 LINE 補送" if (token and user) else "ntfy 失敗，且沒有 LINE 可補送")
    if token and user:
        return line(token, user, text, retry_key)
    return False


def send_test(env=os.environ, sender=push, ntfy=push_ntfy):
    """手動確認通知設定用；每個有設定的管道各傳一則給自己。"""
    token, user = env.get("LINE_TOKEN", "").strip(), env.get("LINE_USER_ID", "").strip()
    topic = env.get("NTFY_TOPIC", "").strip()
    if not topic and not (token and user):
        sys.exit("缺少 secrets：NTFY_TOPIC，或 LINE_TOKEN＋LINE_USER_ID")
    ok = True
    if topic:
        good = ntfy(topic, "天氣預測｜測試訊息\n收到這則代表 ntfy 通知設定成功。")
        print("ntfy 測試", "已送出" if good else "失敗")
        ok = ok and good
    if token and user:
        good = sender(token, user, "天氣預測｜測試訊息\n收到這則代表 LINE 通知設定成功。", str(uuid.uuid4()))
        print("LINE 測試", "已送出" if good else "失敗")
        ok = ok and good
    if not ok:
        sys.exit("測試推播失敗")


if __name__ == "__main__":
    send_test()
