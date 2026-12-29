#!/usr/bin/env python3
"""轉涼提示：明天最高溫比今天低很多時，產一張各區比較圖並傳 LINE。
今天與明天的各區高低溫都取自早報同一次抓取的縣市預報（morning 狀態目錄的 state.json）。
用法: cooldown.py need|build <輸出目錄> <狀態目錄> <早報狀態目錄>   或   cooldown.py push <狀態目錄>
環境變數 MORNING_MODE 與早報共用：auto（排程，達標才做）/ preview（只產圖，不達標也做）/ send（立刻產圖並傳送）"""
import json, os, shutil, sys, uuid
from datetime import datetime, timedelta, time as clock

import fetch
import morning

START, END = clock(17, 30), clock(21, 0)
HOME = "竹、苗"       # 竹東所在區：觸發、主標、有雨標記、穿著提醒都只看這一區（瓜瓜 2026-12-30 07:47）
DROP_MIN = 4          # 竹苗明天最高溫比今天低這麼多（°C）才提示；他區降溫只進表內
RAIN_MIN = 50         # 竹苗降雨機率達這個值（%），標「有雨」（只講事實，不寫帶傘）
KEEP = 3              # 網站上保留幾張，LINE 聊天室裡的舊圖連結才不會馬上失效
WX = {"rain": "容易下雨", "sunrain": "陰短暫雨", "cloud": "多雲時陰", "suncloud": "晴時多雲", "sun": "晴朗"}
WXCOLOR = {"容易下雨": morning.BLUE, "陰短暫雨": morning.TEAL, "多雲時陰": "#8C97AD", "晴時多雲": "#F2A93B", "晴朗": "#F2A93B"}


def analyze(today, tomorrow):
    """today: 早報存的 [{name, lo, hi}]；tomorrow: morning.regions() 的結果。缺資料的欄位維持 None，不補值。"""
    t = {r["name"]: r for r in today}
    rows = []
    for r in tomorrow:
        old = t.get(r["name"]) or {}
        pops = [p for p in r["pops"] if p is not None]
        drop = None if old.get("hi") is None or r["hi"] is None else old["hi"] - r["hi"]
        rows.append({"name": r["name"], "th": old.get("hi"), "tl": old.get("lo"), "mh": r["hi"], "ml": r["lo"],
                     "wx": WX.get(morning.kind(r)), "pop": max(pops) if pops else None, "drop": drop,
                     "missing": r.get("total", 0) - r.get("count", r.get("total", 0))})
    home = next((r for r in rows if r["name"] == HOME), {})
    drop, pop = home.get("drop"), home.get("pop")
    return {"rows": rows, "max_drop": drop, "triggered": drop is not None and drop >= DROP_MIN,
            "rain": [HOME] if pop is not None and pop >= RAIN_MIN else []}


def tips(res):
    """只講竹苗的低溫與降雨事實，不寫穿什麼、帶什麼。"""
    home = next((r for r in res["rows"] if r["name"] == HOME), {})
    lo, hi, pop = home.get("ml"), home.get("mh"), home.get("pop")
    if lo is None or hi is None:
        return ["竹苗明天預報不完整。"]
    rain = "竹苗降雨機率無資料。" if pop is None else f"竹苗降雨機率最高 {pop}%。"
    return [f"竹苗明天最低約 {lo}°，最高約 {hi}°。", rain]


def drop_label(dr):
    return "–" if dr is None else (f"-{dr}°" if dr > 0 else ("0°" if dr == 0 else f"+{-dr}°"))


def number_font(size):
    from PIL import ImageFont
    try:
        return ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", size)
    except OSError:
        return morning.font(size, "Bold")


def render(path, res, note, now):
    from PIL import Image, ImageDraw
    BG, CARD, INK, SUB, LINE, BLUE, TEAL = morning.BG, morning.CARD, morning.INK, morning.SUB, morning.LINE, morning.BLUE, morning.TEAL
    f = morning.font
    rows = res["rows"]
    W, H = 1080, 1290 + 132 * max(0, len(rows) - 5)      # 每多一區加一列高
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)

    def tile(w, h, c1, c2):
        a, b = Image.new("RGB", (w, h), c1), Image.new("RGB", (w, h), c2)
        return Image.composite(b, a, Image.linear_gradient("L").rotate(90).resize((w, h)).transpose(Image.FLIP_LEFT_RIGHT))
    mask = Image.new("L", (1000, 230), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, 999, 229], 36, fill=255)
    img.paste(tile(1000, 230, BLUE, TEAL), (40, 40), mask)

    # 標題卡
    d.text((80, 78), "明天轉涼" if res["triggered"] else "明天預報", font=f(76, "Bold"), fill="#FFFFFF")
    if res["rain"]:
        d.rounded_rectangle([412, 100, 572, 154], 27, fill="#FFFFFF")
        d.text((492, 127), "有雨", font=f(30, "Bold"), fill=BLUE, anchor="mm")
        sub = "竹苗有雨"
    else:
        sub = "竹苗高溫比今天低" if res["triggered"] else "明天各區預報"
    d.text((80, 178), sub, font=f(34), fill="#E3ECFB")
    drop = res["max_drop"]
    d.text((1000, 118), drop_label(drop), font=number_font(96), fill="#FFFFFF", anchor="rm")
    d.text((1000, 190), "竹苗高溫變化", font=f(26), fill="#E3ECFB", anchor="rm")

    # 表頭
    top = 290
    d.text((70, top), "區域", font=f(28, "Bold"), fill=SUB)
    for t, x in (("今天", 340), ("明天", 530), ("降溫", 710)):
        d.text((x, top), t, font=f(28, "Bold"), fill=SUB, anchor="ma")
    d.text((830, top), "天氣／降雨機率", font=f(28, "Bold"), fill=SUB)

    # 各區列
    y, rh = top + 52, 132
    pair = lambda hi, lo: "–" if hi is None or lo is None else f"{hi}/{lo}°"
    for r in rows:
        mid = y + (rh - 14) / 2
        d.rounded_rectangle([40, y, 1040, y + rh - 14], 28, fill=CARD, outline=LINE, width=2)
        d.text((70, mid), r["name"], font=f(40, "Bold"), fill=INK, anchor="lm")
        if r.get("missing"):
            d.text((70, mid + 38), f"缺 {r['missing']} 縣市", font=f(20), fill=morning.RED, anchor="lm")
        d.text((340, mid), pair(r["th"], r["tl"]), font=number_font(38), fill=SUB, anchor="mm")
        d.text((530, mid), pair(r["mh"], r["ml"]), font=number_font(42), fill=INK, anchor="mm")
        dr = r["drop"]
        strong = dr is not None and dr >= DROP_MIN
        d.rounded_rectangle([630, y + 24, 790, y + rh - 38], 36, fill=BLUE if strong else "#E3ECFB")
        d.text((710, mid), drop_label(dr), font=number_font(40), fill="#FFFFFF" if strong else BLUE, anchor="mm")
        if r["wx"]:
            d.ellipse([830, y + 31, 850, y + 51], fill=WXCOLOR[r["wx"]])
            d.text((862, y + 41), r["wx"], font=f(26, "Bold"), fill=INK, anchor="lm")
        if r["pop"] is not None:
            d.rounded_rectangle([830, y + 74, 980, y + 90], 8, fill="#E3ECFB")
            d.rounded_rectangle([830, y + 74, 830 + max(16, int(150 * r["pop"] / 100)), y + 90], 8, fill=BLUE if r["pop"] >= 60 else TEAL)
            d.text((1026, y + 82), f"{r['pop']}%", font=number_font(20), fill=SUB, anchor="rm")
        y += rh

    # 提醒卡
    y += 8
    d.rounded_rectangle([40, y, 1040, y + 190], 32, fill=CARD, outline=LINE, width=2)
    d.rounded_rectangle([70, y + 30, 82, y + 160], 6, fill=TEAL)
    d.text((106, y + 28), "竹苗明天", font=f(32, "Bold"), fill=BLUE)
    for i, line in enumerate(tips(res)):
        d.text((106, y + 80 + 44 * i), line, font=f(30), fill=INK)
    d.text((540, H - 56), note, font=f(22), fill=SUB, anchor="mm")
    img.save(path, "JPEG", quality=90, optimize=True)      # LINE 預覽圖上限 1 MB


# ---------- 流程 ----------

def need(state, now, mode):
    if mode in ("preview", "send"):
        return True
    if not (START <= now.time() < END):
        return False
    return not (state and state.get("date") == now.date().isoformat() and state.get("decided"))


def build(outdir, statedir, morningdir, now, mode, draw=render):
    state_path = os.path.join(statedir, "state.json")
    state = morning.load(state_path)
    if not need(state, now, mode):
        return False
    today = now.date().isoformat()
    mstate = morning.load(os.path.join(morningdir, "state.json"))
    if not mstate or mstate.get("date") != today or not mstate.get("regs"):
        print("轉涼提示：沒有今天的早報預報可比較，略過")
        return False
    new_regs = mstate.get("next_regs")
    if not new_regs or not mstate.get("regs_made"):
        print("轉涼提示：今天早報沒有存同一版的明天預報，略過")
        return False
    made = datetime.fromisoformat(mstate["regs_made"])
    # 區名對不上（例如早報在改區名前產的）會讓該區降溫靜默漏判：不改判斷邏輯，只留警告紀錄。
    old_names = {r["name"] for r in mstate["regs"]}
    missing = [r["name"] for r in new_regs if r["name"] not in old_names]
    if missing:
        print("轉涼提示警告：今天早報沒有這些區名，該區無法比較降溫：", "、".join(missing))
    res = analyze(mstate["regs"], new_regs)
    home_row = next((r for r in res["rows"] if r["name"] == HOME), {})
    if home_row.get("mh") is None:                      # 只有竹苗缺才不出；他區缺照出、表內標示
        print("轉涼提示：明天預報不完整，下一輪再試")
        return False
    os.makedirs(statedir, exist_ok=True)
    print("轉涼提示判斷", [(r["name"], r["th"], r["mh"], r["drop"], r["pop"]) for r in res["rows"]],
          f"竹苗降溫={res['max_drop']} 達標={res['triggered']}（門檻 {DROP_MIN}°）")
    # 決策留檔：各區今天/明天/降溫數字存進狀態，publish 時寫成 cool.json。
    # 以前只印在 Actions 日誌，事後（例如查 12/10 晚上有沒有觸發）無從查起。
    decision = {"rows": res["rows"], "max_drop": res["max_drop"], "drop_min": DROP_MIN,
                "rain": res["rain"], "checked": now.isoformat(timespec="seconds")}
    if mode == "auto" and not res["triggered"]:
        morning.dump(state_path, {"date": today, "decided": True, "triggered": False, **decision})
        return False
    name = f"cool-{now:%Y%m%d}-{now:%H%M}.jpg"
    hist = os.path.join(statedir, "hist")
    os.makedirs(hist, exist_ok=True)
    draw(os.path.join(hist, name), res, f"溫度為 6 時後、區內最低到最高・中央氣象署 {made:%m/%d %H:%M} 同一版預報・產圖 {now:%m/%d %H:%M}", now)
    morning.dump(state_path, {"date": today, "decided": mode == "auto", "triggered": res["triggered"],
                              "name": name, "sent": False, **decision})
    return True


def publish(outdir, statedir):
    """每次部署都把保留的圖放進網站（網站資料夾每次都是新的），並發布決策紀錄 cool.json。"""
    os.makedirs(outdir, exist_ok=True)
    state = morning.load(os.path.join(statedir, "state.json"))
    if state and state.get("date"):
        try:
            with open(os.path.join(outdir, "cool.json"), "w", encoding="utf-8") as f:
                json.dump({k: state.get(k) for k in
                           ("date", "decided", "triggered", "sent", "name", "rows",
                            "max_drop", "drop_min", "rain", "checked")},
                          f, ensure_ascii=False, separators=(",", ":"))
        except OSError as e:
            print("轉涼決策紀錄寫檔失敗", type(e).__name__)
    hist = os.path.join(statedir, "hist")
    if not os.path.isdir(hist):
        return
    files = sorted(os.listdir(hist))
    for old in files[:-KEEP]:
        os.remove(os.path.join(hist, old))
    for f in files[-KEEP:]:
        shutil.copyfile(os.path.join(hist, f), os.path.join(outdir, f))


def push(statedir, now, mode, env, sender=morning.push_image):
    state_path = os.path.join(statedir, "state.json")
    state = morning.load(state_path)
    if mode == "preview" or not state or state.get("date") != now.date().isoformat() or not state.get("name"):
        return False
    # decided 只有排程時段內的 auto 產圖才是 True：推版／預覽留下的圖不能被下一輪排程當待送件傳出去
    # （2026-12-30 07:4x 合併推版後，預覽圖在早上被傳進 LINE）
    if mode == "auto" and (state.get("sent") or not state.get("triggered") or not state.get("decided")):
        return False
    token, user, site = (env.get(k, "").strip() for k in ("LINE_TOKEN", "LINE_USER_ID", "SITE_URL"))
    if not (token and user and site):
        print("轉涼提示：缺少 LINE 設定，未傳送")
        return False
    url = f"{site.rstrip('/')}/data/{state['name']}"
    key = str(uuid.uuid5(uuid.NAMESPACE_URL, "cool/" + state["date"])) if mode == "auto" else str(uuid.uuid4())
    if not sender(token, user, url, key):
        return False
    morning.dump(state_path, {**state, "sent": True})
    print("轉涼提示已推播")
    return True


def main(argv, env=os.environ):
    now = datetime.now(fetch.TPE)
    mode = env.get("MORNING_MODE") or "auto"
    cmd = argv[0]
    if cmd == "need":
        state = morning.load(os.path.join(argv[2], "state.json"))
        print(f"need={'true' if need(state, now, mode) else 'false'}")
    elif cmd == "build":
        try:
            if mode != "skip":          # skip＝只把保留的圖放進網站，不產新圖
                build(argv[1], argv[2], argv[3], now, mode)
        except Exception as e:
            msg = str(e) if isinstance(e, (RuntimeError, ValueError)) else type(e).__name__
            print("轉涼提示產生失敗", msg)
        publish(argv[1], argv[2])
    elif cmd == "push":
        push(argv[1], now, mode, env)


if __name__ == "__main__":
    main(sys.argv[1:])
