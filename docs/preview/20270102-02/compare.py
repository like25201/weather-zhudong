"""改前／改後並排（任務 20270102-02）。區間、降雨機率、夜雨：2027-01-02 05:42 排程 log（run 53203823087）。
改後詞與 headline 由本分支程式當場算出；改前詞的來源標在表上。"""
import os, sys
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "scripts"))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "tests"))
import fetch, morning
from test_three_levels_20270102 import JAN2, weekly

BEFORE = {"北、桃": "濕冷（推算）", "竹、苗": "乾冷（早報實收）", "中～嘉": "濕冷（早報實收）",
          "南高屏": "乾冷或偏冷（推算）", "基、宜": "濕冷（推算）", "花、東": "乾冷（早報實收）"}
after = fetch.town_insights(weekly("2027-01-02", 10, 14, 30, 83), word=morning.phrase(JAN2[1]),
                            night_rain=False)["headline"]
rows = [("區", "氣溫", "降雨機率 早/中/晚", "夜雨實測", "改前", "改後")]
for r in JAN2:
    rows.append((r["name"], f"{r['lo']}–{r['hi']}°", "/".join(str(p) for p in r["pops"]) + "%",
                 "有" if r["night_rain"] else "無", BEFORE[r["name"]], morning.phrase(r)))
X = (30, 180, 320, 590, 730, 1020)
img = Image.new("RGB", (1180, 640), "#FFFFFF")
d = ImageDraw.Draw(img)
text = lambda x, y, s, size=24, weight="Regular", fill="#142038": d.text((x, y), s, font=morning.font(size, weight), fill=fill)
text(30, 20, "2027-01-02 早報六區＋網站 headline：改前／改後", 30, "Bold")
for i, row in enumerate(rows):
    y = 90 + i * 50
    d.line([30, y - 8, 1150, y - 8], fill="#D9E1EF")
    for x, s in zip(X, row):
        text(x, y, s, 24, "Bold" if i == 0 or x == X[5] else "Regular")
text(30, 460, "網站 headline 改前（09:11 健康檢查紀錄）：竹東濕冷，10-14°。", 26)
text(30, 505, "網站 headline 改後（重算）：" + after, 26, "Bold")
text(30, 565, "模擬：headline 用的竹東逐日值（10–14°、雨 30%、濕度 83%）依早報概況 log 設定，不是當輪 forecast.json。", 20, fill="#55627D")
text(30, 595, "「推算」：當輪天氣現象與濕度沒有印在 log，改前詞依舊規則推得。這是對照表，不是早報圖實際畫面。", 20, fill="#55627D")
img.save(os.path.join(HERE, "compare.jpg"), quality=90)
print(after, [r[5] for r in rows[1:]])
