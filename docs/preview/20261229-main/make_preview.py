#!/usr/bin/env python3
"""28-01 跟上 main 795f4fc 後的晚報圖卡（假資料）：狀態 2 沒有特報（頁尾不再寫查無）、狀態 9 特報抓不到（寫未確認）。
python3 docs/preview/20261229-main/make_preview.py　需 Pillow 與 Noto CJK。"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "..", "..", d) for d in ("tests", "scripts")]
import eveningcard, evening
from evening_states import NINE, state
for n, slug in ((2, "no-alert"), (9, "alert-unknown")):
    card, text, _ = state(**NINE[n][2])
    eveningcard.draw(card, f"【假資料版面示意】狀態 {n}（跟上 main 795f4fc）").save(
        os.path.join(HERE, f"evening-state{n}-{slug}-FAKE.jpg"), "JPEG", quality=88)
    print(n, "|", evening.summary(card))
