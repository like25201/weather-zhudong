#!/usr/bin/env python3
"""資料抓取失敗/過舊主動告警（改進包）。

背景：2026-12-12~14 多次 fetch 逾時、資料停滯，都是 Liu 貼截圖才知道。
workflow 在 fetch 失敗時呼叫本腳本；同一波故障 2 小時內只告警一次，
恢復後再失敗才重新告警。告警本身失敗不擋任何事（exit 0）。
用法: health_alert.py <state檔> fail|ok
"""
import json, os, sys, uuid
from datetime import datetime, timedelta

import fetch
import notify

THROTTLE = timedelta(hours=2)


def decide(state, now, ok):
    """回 (是否告警, 新 state)。純函式，方便測試。"""
    state = dict(state or {})
    if ok:
        return False, {**state, "last_ok": now.isoformat(timespec="seconds"), "alerted_at": None}
    last = state.get("alerted_at")
    if last:
        try:
            if now - datetime.fromisoformat(last) < THROTTLE:
                return False, state
        except ValueError:
            pass
    return True, {**state, "alerted_at": now.isoformat(timespec="seconds")}


def main(argv, env=os.environ):
    path, mode = argv[0], argv[1]
    try:
        state = json.load(open(path, encoding="utf-8"))
    except Exception:
        state = {}
    now = datetime.now(fetch.TPE)
    alert, state = decide(state, now, mode == "ok")
    if mode != "ok":
        state["fail_count"] = state.get("fail_count", 0) + 1
    else:
        state["fail_count"] = 0
    if alert:
        text = (f"天氣站告警：{now:%m/%d %H:%M} 資料抓取失敗（連續第 {state['fail_count']} 輪），"
                f"本輪以舊資料降級或保留上一版。若連續失敗，站台資料會逐漸過舊。")
        sent = False
        try:
            sent = bool(notify.send(env, text, str(uuid.uuid4())))
        except Exception as e:
            print("告警送出例外：", type(e).__name__)
        print("告警送出結果：", "成功" if sent else "失敗（不記節流，下一輪重試）")
        if not sent:
            # 修正包：舊版先寫 alerted_at 再送、送失敗也吞掉，2 小時內不再告警，
            # 2026-12-15 凌晨三輪失敗可能因此一封告警都沒收到。改送成功才節流。
            state["alerted_at"] = None
    elif mode != "ok":
        print(f"抓取失敗但在節流期內，不重複告警（連續第 {state['fail_count']} 輪）")
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False)
    except OSError:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
