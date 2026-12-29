#!/usr/bin/env python3
"""任務 20261228-01 版面預覽：九種狀態全部是假資料；第十張用任務卡 Liu 截圖上的 12/29 數字。
python3 docs/preview/20261228/make_preview.py　需 Pillow 與 Noto CJK。"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "..", "..", d) for d in ("tests", "scripts")]
import eveningcard
from PIL import Image, ImageDraw
from morning import font
from evening_states import NINE, state


def save(card, name, label):
    path = os.path.join(HERE, name + ".jpg")
    eveningcard.draw(card, label).save(path, "JPEG", quality=88)
    print(name, "|", card["verdict"]["head"], "|", card["verdict"]["basis"])
    return path


paths = [save(state(**kw)[0], f"state{n}-{slug}-FAKE", f"【假資料版面示意】狀態 {n} {title}")
         for n, (slug, title, kw) in NINE.items()]

# 12/29：竹東氣溫、雨四時段、體感、無特報取自任務卡引述的 Liu 晚報截圖；其餘（之後兩天、五區、台北、現象）是假的。
card = state(**{**NINE[2][2], "felt": (14, 20), "today": None, "later": ((None, None, None), (None, None, None))})[0]
card.update(regions=[], next=[], outlook="", taipei_low=None, wx=[])      # 天氣現象與體感時段截圖沒給：現象不放
card["verdict"] = __import__("verdict").judge(card)
# 之後兩天與五區沒有真值：整段裁掉，只留竹東部分
full = os.path.join(HERE, "evening-1229-SCREENSHOT-VALUES.jpg")
eveningcard.draw(card, "").save(full, "JPEG", quality=92)
with Image.open(full) as m:
    out = Image.new("RGB", (1080, 1010), eveningcard.BG)
    out.paste(m.crop((0, 0, 1080, 898)), (0, 0))
c = ImageDraw.Draw(out)
for i, line in enumerate(("低溫特報查無生效中（只涵蓋低溫特報）", "竹東數字取自任務卡引述的 19:01 晚報截圖，非本次抓取",
                          "體感時段名（清晨）為示意；天氣現象、之後兩天、五區不放")):
    c.text((40, 904 + i * 34), line, font=font(28, "Regular"), fill=eveningcard.GRAY)
out.save(full, "JPEG", quality=90)

# 九張併成一張總覽（手機寬度 360）
thumbs = []
for p in paths:
    with Image.open(p) as m:
        thumbs.append(m.resize((360, round(m.height * 360 / m.width)), Image.LANCZOS))
h = max(t.height for t in thumbs)
sheet = Image.new("RGB", (360 * 3 + 40, h * 3 + 40), "#333333")
for i, t in enumerate(thumbs):
    sheet.paste(t, (10 + i % 3 * 370, 10 + i // 3 * (h + 10)))
sheet.save(os.path.join(HERE, "overview-FAKE.jpg"), "JPEG", quality=85)
