#!/usr/bin/env python3
"""12/29 合併前三項修正的預覽（瓜瓜 09:11 裁決第 1、2、4 點）。全部是假資料。
在 28-01＋29-01 試併後的程式上跑：python3 docs/preview/20261229-fix/make_preview.py（需 Pillow、Noto CJK、node）。"""
import json, os, subprocess, sys, tempfile
from datetime import datetime, timedelta, timezone
from unittest import mock
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..", "..")
sys.path[:0] = [os.path.join(ROOT, d) for d in ("tests", "scripts")]
import eveningcard, insights, morning
from evening_states import NINE, state

out = []
# 1. 晚報狀態 8「降雨機率偏高」（改前寫「降雨機率偏高，出門帶傘」）
kw = dict(lo=19, hi=23, pops=(60, 40, 50, 40), wx="陰", today=23, taipei=19, felt=(19, 23),
          later=((19, 24, 20), (19, 23, 20)))
card, text, _ = state(**kw)
eveningcard.draw(card, "【假資料版面示意】狀態 8 降雨機率偏高（合併前修正）").save(
    os.path.join(HERE, "evening-state8-wet-FAKE.jpg"), "JPEG", quality=88)
out += ["## 1. 晚報狀態 8 主標", f"主標：{card['verdict']['head']}", f"依據：{card['verdict']['basis']}",
        "文字版：", text, ""]

# 2. 網站出門準備
js = r"""
const fs = require('fs');
const src = fs.readFileSync(process.argv[2], 'utf8');
eval(src.match(/function advice\([\s\S]*?\n\}/)[0] + ';globalThis.advice = advice');
for (const [name, a] of [["雨 80%（15 時起）", [[14,18],[80,60],[3],"15 時"]], ["雨 40%（9 時起）", [[14,18],[40,20],[3],"9 時"]], ["雨 20%", [[14,18],[20],[3],""]]])
  console.log(name + "：" + advice(...a).tips.join("・"));
"""
with tempfile.TemporaryDirectory() as d:
    p = os.path.join(d, "t.js"); open(p, "w").write(js)
    r = subprocess.run(["node", p, os.path.join(ROOT, "site", "app.js")], capture_output=True, text=True, check=True)
out += ["## 2. 網站「出門準備」（改前：雨 ≥70% 寫「一定要帶雨具」、≥30% 寫「帶雨具備用」）", r.stdout.strip(), ""]

# 3. 提前預警去重
TPE = timezone(timedelta(hours=8))
day = lambda d, lo, hi, pop: {"date": d, "lo": lo, "hi": hi, "pop": pop, "rh": 80, "wx": []}
def run(items, **kw):
    with tempfile.TemporaryDirectory() as d:
        open(os.path.join(d, "img.jpg"), "wb").write(b"x")
        st = {"date": "2026-12-29", "made": "2026-12-29T05:42:00+08:00", "mode": "auto",
              "layout": morning.LAYOUT, "sent": False, "warning_items": items, **kw}
        json.dump(st, open(os.path.join(d, "state.json"), "w", encoding="utf-8"), ensure_ascii=False)
        sent = []
        import io, contextlib
        buf = io.StringIO()
        with mock.patch.object(morning.notify, "send", lambda e, t, k: sent.append(t) or True), contextlib.redirect_stdout(buf):
            morning.push(d, datetime(2026, 12, 29, 5, 43, tzinfo=TPE), "auto",
                         {"LINE_TOKEN": "t", "LINE_USER_ID": "u", "SITE_URL": "https://x"}, sender=lambda *a: True)
        return sent, [l for l in buf.getvalue().splitlines() if "去重" in l]
old = "12/31 竹東一帶將有明顯變化（低溫約 13°、降雨機率升至 80%），請注意保暖，出門記得帶傘。"
base = [day("2026-12-29", 15, 20, 30), day("2026-12-30", 16, 24, 20)]
cases = [("舊文案已推、新文案同一事件", base + [day("2026-12-31", 13, 22, 80)]),
         ("同一天低溫再降到 10°（升級）", base + [day("2026-12-31", 10, 22, 80)]),
         ("1/1 新日期", base + [day("2026-12-31", 13, 22, 80), day("2027-01-01", 11, 17, 10)])]
out += ["## 3. 提前預警去重（已推紀錄只有舊文案：" + old + "）"]
for name, days in cases:
    items = insights.early_warning(days)["items"]
    sent, logs = run(items, warning_sent_items=[old])
    out += [f"- {name}：{'推 ' + repr(sent[0]) if sent else '不推'}"] + [f"  log：{l}" for l in logs]
open(os.path.join(HERE, "preview.txt"), "w", encoding="utf-8").write("\n".join(out) + "\n")
print("\n".join(out))
