#!/usr/bin/env python3
"""明天 12/31 的晚報圖卡：數值抄自正式資料的 Actions log（run 52638720503，12/30 07:40 台北，晚報 preview 步驟）。
不是完整重跑：log 沒有白天「天氣現象」，所以主標可能少了「陰天為主／晴到多雲」前綴。
evening-real-values.jpg 用修正後的判定；頁尾有標明。需 Pillow 與 Noto CJK。"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "scripts"))
import eveningcard, evening, verdict

region = lambda n, t, r, w: {"name": n, "temp": t, "rain": r, "word": w, "short": ""}
card = {
    "day": "2026-12-31", "note": "", "wnote": "", "temp": "16–22°", "diff": "6°", "lo": 16, "hi": 22,
    "pops": [("清晨", "20%"), ("上午", "10%"), ("下午", "10%"), ("晚上", "20%")], "pop_values": [20, 10, 10, 20],
    "taipei": "18°", "taipei_low": 18, "level": "未達分級", "today_hi": 23, "wx": [], "rh": None,
    "lasting": "竹東自 1月1日 6 時起連續約 27 小時在 13° 以下", "lasting_covers": False, "radiative": None,
    "alert": {"state": "none"}, "felt": None, "felt_high": None, "card_felt": None, "felt_red": False,
    "next": [("1/1", "11–13°", "雨20%"), ("1/2", "11–16°", "")],
    "outlook": verdict.outlook({"hi": 22, "pop": None}, {"hi": 16, "pop": None}),
    "regions": [region("北、桃", "16–22°", "雨20%", "稍涼"), region("竹、苗", "16–23°", "雨20%", "溫差稍大"),
                region("中～嘉", "16–25°", "雨10%", "溫差稍大"), region("南高屏", "17–27°", "雨0%", "溫差稍大"),
                region("基、宜", "17–24°", "雨50%", "濕涼"), region("花、東", "20–26°", "雨50%", "稍涼")],
    "card_source": "資料：中央氣象署",
}
card["verdict"] = verdict.judge(card)
eveningcard.draw(card, "【預覽：正式資料 12/30 07:40 log 數值重畫，未推播】").save(
    os.path.join(HERE, "evening-real-values.jpg"), "JPEG", quality=90)
print(card["verdict"])
print(evening.summary(card))
