"""任務 20261229-01 預覽：python3 docs/preview/20261229/make_preview.py（需 Pillow 與 Noto CJK）。

real-1229：12/29 早報。真值來源——
  各縣市低高溫、舊口徑各區降雨機率、竹東 15–20°、清晨體感 16°：Actions run 52391430091（12/29 05:42）早報 log
  昨日各縣市低高溫：run 52175629587（12/28 05:42）早報 log
  竹東降雨機率 70%、濕度 94%：任務板 20261228-01 裁決引述的 forecast.json（12/28 21:11），逐時值為同值鋪開
代用／缺：各區降雨機率用舊口徑「區內平均」代替區內最高（縣市值沒進 log，實際最高只會 ≥ 圖上值；
中～嘉與南高屏沿用原中～屏同一組）；天氣現象、各縣市濕度、雨量圖、測站氣壓風向沒有取得。
boundary-FAKE：全假資料，看體感顯示、雨量 mm 與「下得久」、六欄。"""
import os, sys
from datetime import datetime
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "scripts"))
from PIL import Image, ImageDraw
import feel, fetch, morning, scene

now = datetime(2026, 12, 29, 5, 42, tzinfo=fetch.TPE)
DAY = "2026-12-29"


def rows(key, values):
    return [{"t": f"{DAY}T{h:02d}:00:00+08:00", key: str(v)} for h, v in values]


def hourly(temps, pop, rh):
    hours = (6, 9, 12, 15, 18, 21)
    return {"ok": True, "data": {"溫度": rows("Temperature", temps), "相對濕度": rows("RelativeHumidity", [(h, rh) for h in hours]),
                                 "3小時降雨機率": rows("ProbabilityOfPrecipitation", [(h, pop) for h in hours])}}


def felt(value):
    return {"fetched": now.isoformat(), "data": [{"t": f"{DAY}T{h:02d}:00", "at": value if h == 6 else value + 3}
                                                 for h in range(24)]}


def make(name, regs, note, hour, at, prev, rainmap=None, summary=None):
    today = next([r["lo"], r["hi"]] for r in regs if r["name"] == "竹、苗")
    home = feel.today_line({"hourly": hour}, felt(at), now, None)
    lines = morning.overview_lines(hour, DAY, prev, today)
    out = os.path.join(HERE, f"{name}.jpg")
    morning.render(out, now, regs, note, rainmap=rainmap, rain_summary=summary, home=home,
                   judgement=lines, sketch=scene.facts(regs, [], None, "", now))
    with Image.open(out) as m:          # 手機寬度縮圖
        m.resize((360, round(m.height * 360 / m.width)), Image.LANCZOS).save(os.path.join(HERE, f"{name}-phone.jpg"), quality=90)
    print(name, home, lines, [(r["name"], r["lo"], r["hi"], r["pops"], morning.phrase(r)) for r in regs], sep="\n  ")


# ---- 12/29 真值 ----
T = dict(臺北市=(17, 21), 新北市=(16, 21), 桃園市=(15, 20), 新竹市=(16, 20), 新竹縣=(15, 20), 苗栗縣=(15, 21),
         臺中市=(17, 22), 彰化縣=(17, 22), 南投縣=(15, 22), 雲林縣=(16, 22), 嘉義市=(15, 23), 嘉義縣=(16, 22),
         臺南市=(17, 23), 高雄市=(18, 25), 屏東縣=(17, 26), 基隆市=(17, 20), 宜蘭縣=(15, 20), 花蓮縣=(17, 22), 臺東縣=(18, 24))
OLD_POP = {"北、桃": [70, 70, 80], "竹、苗": [70, 70, 70], "中～嘉": [30, 20, 30], "南高屏": [30, 20, 30],
           "基、宜": [70, 80, 90], "花、東": [50, 30, 30]}
real = morning.regions({c: (lo, hi, [None] * 3, [], None) for c, (lo, hi) in T.items()})
for r in real:
    r["pops"] = OLD_POP[r["name"]]
make("morning-real-1229", real, "預覽：降雨機率為舊口徑區平均代用・天氣現象與雨量圖未取得",
     hourly([(6, 15), (12, 20), (18, 17)], 70, 94), 16, [11, 21])

# ---- 假資料邊界：體感低於低溫 2° 以上照常顯示、雨量小但下得久、雨 10% 不寫濕冷 ----
fake = {c: (lo, hi, [70, 70, 70] if c in ("新竹市", "新竹縣", "苗栗縣") else [10, 10, 10], ["陰"], 92)
        for c, (lo, hi) in T.items()}
regs = morning.regions(fake)
src = os.path.join(HERE, "_fake_rain.png")
rain = Image.new("RGB", (830, 1000), "#FFFFFF")
ImageDraw.Draw(rain).ellipse([430, 180, 620, 420], fill="#309901")
rain.save(src)
summary = morning.rain_summary_text(morning.rain_max_from_image(src))
make("boundary-FAKE", regs, "【假資料版面示意】", hourly([(6, 15), (12, 20), (18, 17)], 70, 94), 12, [11, 21], src, summary)
os.remove(src)
