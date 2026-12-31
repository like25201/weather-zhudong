"""任務 20270101-01 預覽：同一份 2027-01-01 真實資料跑 morning.build。只產圖，不推播。
用法: python render.py <要跑的 repo 根目錄> <輸出目錄>　（real/ 放在本檔旁）"""
import contextlib, io, json, os, shutil, sys, tempfile
from datetime import datetime

here = os.path.dirname(os.path.abspath(__file__))
repo, out = sys.argv[1], sys.argv[2]
sys.path.insert(0, os.path.join(repo, "scripts"))
import fetch, morning, warning_charts

real = os.path.join(here, "real")
load = lambda n: json.load(open(os.path.join(real, n), encoding="utf-8"))
counties = load("counties.json")
morning.counties = lambda records: records          # 存下來的已是整理過的格式
os.makedirs(out, exist_ok=True)
with tempfile.TemporaryDirectory() as tmp:
    site, st = os.path.join(tmp, "site"), os.path.join(tmp, "state")
    os.makedirs(site), os.makedirs(st)
    for n in ("forecast.json", "feel.json", "obs.json", "typhoon.json"):
        shutil.copy(os.path.join(real, n), site)
    for m in load("typhoon.json")["maps"]["data"]:
        if m.get("label") in ("0–12 小時", "0-12 小時"):
            dst = os.path.join(site, m["file"])
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy(os.path.join(real, "qpf12.png"), dst)
    # forecast.json 裡的提前預警是抓取當下用舊版算的；這裡用本次要跑的版本重算（正式環境兩處同一版）
    fc = load("forecast.json")
    fc["insights"]["data"] = fetch.town_insights(fc["weekly"]["data"], fc["hourly"]["data"], fetch._fresh_data(fc.get("taipei")))
    with open(os.path.join(site, "forecast.json"), "w", encoding="utf-8") as f:
        json.dump(fc, f, ensure_ascii=False)
    shutil.copy(os.path.join(real, "state.json"), st)
    sent = load("state.json")
    now = datetime.fromisoformat(sent["made"])
    log = io.StringIO()
    with contextlib.redirect_stdout(log):
        morning.build(site, st, now, "send", "x", get_records=lambda: counties["d089"], get_week=lambda: counties["d091"])
    state = json.load(open(os.path.join(st, "state.json"), encoding="utf-8"))
    shutil.copy(os.path.join(st, "img.jpg"), os.path.join(out, "card.jpg"))
    fc_days = load("forecast.json")["insights"]["data"]["days"]
    assert warning_charts.render_cold(os.path.join(out, "week.jpg"), counties["d091"], fc_days, now.date(), f"{now:%m/%d %H:%M} 產圖")
    with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as f:
        json.dump({"warning_items": [i["text"] for i in state["warning_items"]], "judgement": state["judgement"],
                   "log": log.getvalue().splitlines()}, f, ensure_ascii=False, indent=1)
