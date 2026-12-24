#!/usr/bin/env python3
"""氣象署低溫特報即時推播（LINE）。用法：coldalert.py <資料目錄> <狀態檔>

資料集 W-C0033-004（低溫特報，CAP 欄位、鄉鎮層級）。編號與欄位依公開函式庫
minchao/go-cwa 的樣本，尚未用本站授權碼實抓核對；格式不符就只記錄、不推播。
推播規則：新發布推一則；仍在效期內的同一波只在燈號升級（全臺最高或竹東）時再推。
"""
import os, sys, uuid
from datetime import datetime, timedelta

import fetch, insights, morning, notify

DATASET = "W-C0033-004"
RANK = {"黃色": 1, "橙色": 2, "紅色": 3}
NAME = {v: k for k, v in RANK.items()}
ZHUDONG = "新竹縣竹東"
NEW_GAP = timedelta(hours=6)    # 上一則失效超過這麼久才又出現，算新發布


def _time(text):
    try:
        t = datetime.fromisoformat(str(text).strip())
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=fetch.TPE)


def parse(records, now):
    """records → 目前未失效的低溫特報彙整；沒有回 None。格式不符丟 ValueError。"""
    infos = records.get("info") if isinstance(records, dict) else None
    if not isinstance(infos, list):
        raise ValueError("回應沒有 records.info")
    act = {"rank": 0, "zhudong": 0, "areas": False, "counties": {}, "onset": None, "expires": None, "desc": ""}
    found = False
    for i in infos:
        if not isinstance(i, dict):
            raise ValueError("info 格式不符")
        head = str(i.get("headline") or "")
        if "低溫" not in head + str(i.get("event") or "") or "解除" in head:
            continue
        if not str(i.get("language") or "zh-TW").startswith("zh"):
            continue
        expires = _time(i.get("expires"))
        if expires is None:
            raise ValueError("缺 expires")
        if expires <= now:
            continue
        found = True
        params = {p.get("valueName"): str(p.get("value") or "") for p in i.get("parameter") or []}
        label = params.get("alert_color", "") + params.get("severity_level", "")
        rank = next((r for c, r in RANK.items() if c in label), 0)
        towns = [str(a.get("areaDesc") or "") for a in i.get("area") or []]
        for t in towns:
            if len(t) >= 3:
                county = t[:3]
                act["counties"][county] = max(rank, act["counties"].get(county, 0))
        act["areas"] = act["areas"] or bool(towns)
        if any(t.startswith(ZHUDONG) for t in towns):
            act["zhudong"] = max(act["zhudong"], rank or 1)
        onset = _time(i.get("onset") or i.get("effective"))
        if onset and (act["onset"] is None or onset < act["onset"]):
            act["onset"] = onset
        if act["expires"] is None or expires > act["expires"]:
            act["expires"] = expires
        if rank >= act["rank"]:
            act["rank"], act["desc"] = rank, str(i.get("description") or "").strip()
    return act if found else None


def decide(state, act, now):
    """回傳 (推播原因或 None, 推播成功後要存的狀態)。降級不推，已推過的最高燈號保留。"""
    prev = state or {}
    end = _time(prev.get("expires"))
    live = end is not None and now - end < NEW_GAP
    old_rank, old_home = (prev.get("rank", 0), prev.get("zhudong", 0)) if live else (0, 0)
    reason = None
    if not live:
        reason = "新發布"
    elif act["zhudong"] > old_home:
        reason = "竹東升級" if old_home else "新增竹東"
    elif act["rank"] > old_rank:
        reason = "燈號升級"
    expires = max(act["expires"], end) if live else act["expires"]
    return reason, {"rank": max(old_rank, act["rank"]), "zhudong": max(old_home, act["zhudong"]),
                    "expires": expires.isoformat()}


def our_grade(taipei, act, now):
    """特報期間的本站分級（台北預報低溫）；沒有預報或沒達 14° 照實寫。"""
    first = max(act["onset"] or now, now).astimezone(fetch.TPE).date()
    last = act["expires"].astimezone(fetch.TPE).date()
    days = [(d, lo) for d, lo in sorted((taipei or {}).items()) if first.isoformat() <= d <= last.isoformat()]
    if not days:
        return "本站分級：這段期間沒有台北預報資料"
    parts = [f"{int(d[5:7])}/{int(d[8:])} {lo:g}°{insights.cold_level(lo) or '未達分級'}" for d, lo in days]
    return "本站分級（台北預報低溫）：" + "、".join(parts)


def message(act, reason, taipei, now):
    color = lambda r: NAME[r] + "燈號" if r else "燈號未標示"
    stamp = lambda t: f"{t.astimezone(fetch.TPE):%m/%d %H:%M}" if t else "未標示"
    if not act["areas"]:
        home, where = "竹東：特報未附鄉鎮名單，無法判斷", "涵蓋縣市：未標示"
    else:
        home = f"竹東：在名單內（{color(act['zhudong'])}）" if act["zhudong"] else "竹東：不在名單內"
        groups = []
        for r in sorted(set(act["counties"].values()), reverse=True):
            names = "、".join(c for c, v in act["counties"].items() if v == r)
            groups.append(f"{color(r)} {names}")
        where = "涵蓋縣市（部分鄉鎮也算）：" + "；".join(groups)
    lines = [f"低溫特報｜{reason}｜最高{color(act['rank'])}", home, where,
             f"有效：{stamp(act['onset'])}～{stamp(act['expires'])}", our_grade(taipei, act, now)]
    if act["desc"]:
        lines.append("氣象署：" + act["desc"])
    return "\n".join(lines)


def run(datadir, state_path, env, now, get=fetch.get, send=notify.push):
    """回傳是否有推播。任何抓取／格式問題只記錄，不推、不改狀態。"""
    key = env.get("CWA_API_KEY", "").strip()
    token, user = env.get("LINE_TOKEN", "").strip(), env.get("LINE_USER_ID", "").strip()
    if not key:
        print("低溫特報：缺 CWA_API_KEY，未驗證")
        return False
    try:
        act = parse(get(DATASET, key), now)
    except Exception as e:
        why = str(e) if isinstance(e, (RuntimeError, ValueError)) else type(e).__name__
        print("低溫特報：抓不到或格式不符，未驗證，不推播", why)
        return False
    if act is None:
        print("低溫特報：目前沒有生效中的特報")
        return False
    reason, new_state = decide(morning.load(state_path), act, now)
    if reason is None:
        # 沒升級：只更新效期
        morning.dump(state_path, new_state)
        print("低溫特報：同一特報未升級，不重推")
        return False
    if not (token and user):
        print("低溫特報：缺 LINE 設定，未傳送")
        return False
    taipei = morning.taipei_lows_from(morning.load(os.path.join(datadir, "forecast.json")))
    seed = f"cold/{new_state['rank']}/{new_state['zhudong']}/{act['onset']}/{act['expires']}"
    if not send(token, user, message(act, reason, taipei, now), str(uuid.uuid5(uuid.NAMESPACE_URL, seed))):
        return False                 # 不存狀態，下一輪重試
    morning.dump(state_path, new_state)
    print("低溫特報已推播：", reason)
    return True


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2], os.environ, datetime.now(fetch.TPE))
