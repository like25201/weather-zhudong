"""改前／改後並排（任務 20270102-03）。改後文字由本分支程式當場算出。
早報：2027-01-02 05:42 排程 log（run 53203823087）；晚報：2027-01-02 晚上看 01-03（run 53288042138、53280936127）。"""
import os, sys
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
for p in ("scripts", "tests"):
    sys.path.insert(0, os.path.join(HERE, "..", "..", "..", p))
import morning, verdict
from test_wording_levels_20270102 import evening, jan2_lines

# 改前：早報是當輪 log 原句；晚報主標 log 沒印，是用改前程式（30710eb）和同一批 log 數值重算
MORNING_BEFORE = ["竹東全天寒冷", "依據：高低溫和昨天差不到2°、氣溫10–14°、體感7°", "另：雨30%、濕度83%"]
EVENING_BEFORE = "強烈大陸冷氣團來襲，體感嚴寒"
blocks = [
    ("實際資料｜1/2 早報判讀（竹苗格：乾冷；夜雨 6/127 站、雨 30%、濕度 83%）", MORNING_BEFORE, jan2_lines("乾冷")),
    ("實際資料｜1/2 晚報看 1/3 的主標（竹苗格：乾冷 10–17°、雨最高 10%；竹東 9–16°）", [EVENING_BEFORE], [evening()]),
    ("模擬｜降雨機率改成 50%（中間級）的早報判讀", ["竹東全天寒冷", "依據：高低溫和昨天差不到2°、氣溫10–14°、體感7°", "另：雨50%、濕度83%"],
     jan2_lines("寒冷", pop=50)),
    ("模擬｜降雨機率改成 50%（中間級）的晚報主標", ["強烈大陸冷氣團濕冷"], [evening("寒冷", pops=(50,) * 4)]),
]
img = Image.new("RGB", (1300, 900), "#FFFFFF")
d = ImageDraw.Draw(img)


def text(x, y, s, size=22, weight="Regular", fill="#142038"):
    d.text((x, y), s, font=morning.font(size, weight), fill=fill)


text(30, 18, "判讀句與晚報主標：改前／改後", 30, "Bold")
y = 80
for title, before, after in blocks:
    d.line([30, y - 8, 1270, y - 8], fill="#D9E1EF", width=2)
    text(30, y, title, 22, "Bold", "#1747A6")
    y += 40
    text(30, y, "改前", 20, "Bold", "#55627D")
    text(670, y, "改後", 20, "Bold", "#55627D")
    for i in range(max(len(before), len(after))):
        for x, col, w in ((30, before, "Regular"), (670, after, "Bold")):
            if i < len(col):
                text(x, y + 30 + i * 34, col[i], 22, w)
    y += 60 + 34 * max(len(before), len(after))
text(30, y, "說明：早報逐時值是照 log 的高低溫、最高降雨機率、濕度重排，不是原始 forecast.json。這是文字對照表，不是早晚報圖實際畫面。", 19, fill="#55627D")
img.crop((0, 0, 1300, y + 45)).save(os.path.join(HERE, "compare.jpg"), quality=90)
print([a for _, _, a in blocks])
