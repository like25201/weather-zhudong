"""把現行／修正兩次 render.py 的輸出拼成並排對照圖。用法: python compose.py <現行目錄> <修正目錄>"""
import json, os, sys

here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, "..", "..", "..", "scripts"))
import morning
from PIL import Image, ImageDraw

old, new = sys.argv[1], sys.argv[2]
BG, INK, BLUE, RED = "#FFFFFF", "#142038", "#1747A6", "#C62828"


def side(name, title, path):
    a, b = (Image.open(os.path.join(d, name)) for d in (old, new))
    img = Image.new("RGB", (a.width + b.width + 24, max(a.height, b.height) + 150), "#8A9099")
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, img.width, 150], fill=BG)
    d.text((img.width / 2, 42), title, font=morning.font(46, "Bold"), fill=INK, anchor="mm")
    for x, art, word, color in ((0, a, "現行（main ff49a81）", RED), (a.width + 24, b, "修正（預覽分支）", BLUE)):
        d.text((x + art.width / 2, 112), word, font=morning.font(40, "Bold"), fill=color, anchor="mm")
        img.paste(art, (x, 150))
    img.save(path, "JPEG", quality=87, optimize=True)


side("card.jpg", "2027-01-01 早報卡（同一份 05:42 資料）", os.path.join(here, "compare-card.jpg"))
side("week.jpg", "週卡標題（同一份資料）", os.path.join(here, "compare-week.jpg"))


def texts(d):
    return json.load(open(os.path.join(d, "result.json"), encoding="utf-8"))["warning_items"]


img = Image.new("RGB", (1600, 2000), BG)
d = ImageDraw.Draw(img)
y = 30


def line(text, size=32, color=INK, weight="Regular", gap=14):
    global y
    for part in morning.wrap(d, text, morning.font(size, weight), 1520, 6):
        d.text((40, y), part, font=morning.font(size, weight), fill=color)
        y += size + gap


line("提前預警文字（2027-01-01 真實資料）", 46, INK, "Bold", 24)
line("現行", 38, RED, "Bold")
for t in texts(old):
    line("・" + t)
y += 20
line("修正", 38, BLUE, "Bold")
for t in texts(new) or ["（不推提前預警：1/2～1/4 是今天這波寒冷的延續，沒有新變化）"]:
    line("・" + t)
y += 50
line("乾冷對照案例（合成假資料，不是 1/1 實況）", 46, INK, "Bold", 24)
for name, r in (("晴朗、濕度 55%、13–21°、降雨 0%、夜裡無雨",
                 {"name": "竹、苗", "lo": 13, "hi": 21, "pops": [0, 0, 0], "wx": ["晴"], "rh": 55, "night_rain": False}),
                ("晴朗、濕度 50%、11–22°、降雨 0%、夜裡無雨",
                 {"name": "竹、苗", "lo": 11, "hi": 22, "pops": [0, 0, 0], "wx": ["晴"], "rh": 50, "night_rain": False}),
                ("同第一例，但夜裡雨量站有雨",
                 {"name": "竹、苗", "lo": 13, "hi": 21, "pops": [0, 0, 0], "wx": ["晴"], "rh": 55, "night_rain": True})):
    icon = {"sun": "太陽", "suncloud": "晴時多雲", "cloud": "雲（無太陽）"}.get(morning.kind(r), morning.kind(r))
    line(f"{name} → 體感詞「{morning.phrase(r)}」、圖示：{icon}", 32)
    x = 40 + 70
    morning.icon(img, x, y + 70, morning.kind(r))
    d.text((x + 120, y + 45), morning.phrase(r), font=morning.font(48, "Bold"), fill=INK)
    y += 170
line("1/1 真實資料中的中～嘉（14–19°、濕度 63%、降雨 10%）修正後仍是「乾冷」。", 32, BLUE, "Bold")
img.crop((0, 0, 1600, y + 30)).save(os.path.join(here, "compare-text.jpg"), "JPEG", quality=90)
