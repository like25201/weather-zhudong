#!/usr/bin/env python3
"""瓜瓜 12/29 21:11 條件的預覽（假資料）：主標被降雨／炎熱佔走時，持續低溫與輻射冷卻仍在依據行。
python3 docs/preview/20261229-main/make_cold_notes.py　需 Pillow 與 Noto CJK。"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "..", "..", d) for d in ("tests", "scripts")]
import eveningcard, verdict
from evening_states import NINE, state
LASTING = "竹東自 12月28日 21 時起已約 9 小時在 13° 以下、預計到 12月30日 9 時、整段約 36 小時"
RADIATIVE = "清晨有輻射冷卻：晴、風速 1 m/s、露點 8°"
for n, extra, slug in ((2, {"radiative": RADIATIVE}, "rain-plus-radiative"),
                       (7, {"radiative": RADIATIVE}, "hot-plus-radiative"),
                       (2, {"lasting": LASTING}, "rain-plus-lasting")):
    card = {**state(**NINE[n][2])[0], **extra}
    card["verdict"] = verdict.judge(card)
    eveningcard.draw(card, f"【假資料版面示意】狀態 {n}＋{'輻射冷卻' if 'radiative' in extra else '持續低溫'}").save(
        os.path.join(HERE, f"evening-state{n}-{slug}-FAKE.jpg"), "JPEG", quality=88)
    print(slug, "|", card["verdict"]["state"], card["verdict"]["head"], "|", card["verdict"]["basis"])
