#!/usr/bin/env python3
"""LINE rich menu／Flex Message（P2-3）：獨立腳本，**沒有接進每小時更新流程**，
也沒有動 morning.py 的 push()／push_image()。

用途：產出 LINE 官方帳號要用的 rich menu 設定 JSON 與早報 Flex Message JSON，
--dry-run 只印出／驗證 JSON，不碰網路、不需要 token；
--create 才真的呼叫 LINE Messaging API，token 只從環境變數
LINE_CHANNEL_ACCESS_TOKEN 讀取，絕不寫進任何檔案。

建立方式：GitHub → Actions → richmenu → Run workflow（.github/workflows/richmenu.yml，
沿用既有 secret LINE_TOKEN；手動觸發才會跑）。
"""
import argparse, json, os, sys, urllib.error, urllib.request

SITE_URL = "https://like25201.github.io/weather-zhudong/"
MENU_W, MENU_H = 2500, 1686          # LINE rich menu 圖片尺寸
API = "https://api.line.me/v2/bot"
DATA_API = "https://api-data.line.me/v2/bot"   # 上傳圖片要用這個網域，用 API 會回 404

# 三格都是開網頁：聊天室裡沒有 webhook，傳訊息類按鈕按了不會有回應，所以不放。
CWA_URL = "https://www.cwa.gov.tw/"
BUTTONS = [
    {"label": "天氣看板", "action": {"type": "uri", "uri": SITE_URL}},
    {"label": "降雨預報", "action": {"type": "uri", "uri": SITE_URL + "#rain"}},
    {"label": "氣象署", "action": {"type": "uri", "uri": CWA_URL}},
]


def build_rich_menu(site_url=SITE_URL, chat_bar_text="天氣看板"):
    """三格等寬 rich menu。回傳可直接 POST 到 /v2/bot/richmenu 的 dict。"""
    widths = [833, 833, 834]         # 合計 2500
    areas, x = [], 0
    for btn, w in zip(BUTTONS, widths):
        action = dict(btn["action"])
        action["uri"] = action["uri"].replace(SITE_URL, site_url)
        areas.append({"bounds": {"x": x, "y": 0, "width": w, "height": MENU_H},
                      "action": {**action, "label": btn["label"]}})
        x += w
    return {"size": {"width": MENU_W, "height": MENU_H}, "selected": False,
            "name": "竹東天氣", "chatBarText": chat_bar_text, "areas": areas}


def validate_rich_menu(menu):
    """檢查 rich menu 結構；有問題就 raise ValueError（dry-run 會先跑這關）。"""
    if not isinstance(menu, dict):
        raise ValueError("rich menu 不是 dict")
    if menu.get("size") != {"width": MENU_W, "height": MENU_H}:
        raise ValueError(f"尺寸必須是 {MENU_W}x{MENU_H}")
    if not menu.get("name") or not menu.get("chatBarText"):
        raise ValueError("name／chatBarText 不可為空")
    areas = menu.get("areas")
    if not isinstance(areas, list) or len(areas) != 3:
        raise ValueError("areas 必須正好 3 格")
    seen = []
    for a in areas:
        b = a.get("bounds") or {}
        x, y, w, h = (b.get(k) for k in ("x", "y", "width", "height"))
        if None in (x, y, w, h) or x < 0 or y < 0 or w <= 0 or h <= 0 or x + w > MENU_W or y + h > MENU_H:
            raise ValueError(f"bounds 超出選單範圍：{b}")
        for ox, oy, ow, oh in seen:      # 格子不可重疊
            if x < ox + ow and ox < x + w and y < oy + oh and oy < y + h:
                raise ValueError("areas 重疊")
        seen.append((x, y, w, h))
        act = a.get("action") or {}
        if act.get("type") == "uri":
            if not str(act.get("uri", "")).startswith("https://"):
                raise ValueError("uri 動作必須是 https 連結")
        elif act.get("type") == "message":
            if not act.get("text"):
                raise ValueError("message 動作必須有文字")
        else:
            raise ValueError(f"不支援的動作：{act.get('type')}")
    return True


def build_flex_morning(date_label, regions, site_url=SITE_URL, image_url=None):
    """早報 Flex Message。regions: [{name, lo, hi, pops:[早,中,晚], phrase}]，
    lo/hi/pops 缺值用 None（顯示「–」，不補值）。image_url 有才放 hero 圖。"""
    if not regions:
        raise ValueError("regions 不可為空")
    rows = []
    for r in regions:
        temp = "–" if r.get("lo") is None else f"{r['lo']}–{r['hi']}°"
        pops = r.get("pops") or [None, None, None]
        pop_txt = "／".join("–" if p is None else f"{p}%" for p in pops[:3])
        rows.append({"type": "box", "layout": "horizontal", "contents": [
            {"type": "text", "text": r["name"], "weight": "bold", "flex": 2},
            {"type": "text", "text": temp, "flex": 2},
            {"type": "text", "text": pop_txt, "flex": 3, "align": "end"},
            {"type": "text", "text": r.get("phrase") or "", "flex": 2, "align": "end"}]})
    body = {"type": "box", "layout": "vertical", "contents": [
        {"type": "text", "text": "竹東天氣・每日早報", "weight": "bold", "size": "lg"},
        {"type": "text", "text": date_label, "color": "#55627D", "size": "sm"},
        {"type": "separator", "margin": "md"},
        *rows,
        {"type": "text", "text": "降雨機率為早／中／晚三段。僅供參考，以中央氣象署官網為準。",
         "color": "#55627D", "size": "xs", "wrap": True, "margin": "md"}]}
    bubble = {"type": "bubble", "body": body,
              "footer": {"type": "box", "layout": "vertical", "contents": [
                  {"type": "button", "style": "primary",
                   "action": {"type": "uri", "label": "開啟天氣看板", "uri": site_url}}]}}
    if image_url:
        bubble["hero"] = {"type": "image", "url": image_url, "size": "full",
                          "aspectRatio": "3:4", "aspectMode": "cover"}
    return {"type": "flex", "altText": f"竹東天氣早報（{date_label}）",
            "contents": bubble}


def validate_flex(msg):
    """檢查 Flex Message 結構；有問題就 raise ValueError。"""
    if not isinstance(msg, dict) or msg.get("type") != "flex":
        raise ValueError("不是 Flex Message")
    if not msg.get("altText"):
        raise ValueError("altText 不可為空")
    bubble = msg.get("contents") or {}
    if bubble.get("type") != "bubble" or not isinstance(bubble.get("body"), dict):
        raise ValueError("contents 必須是 bubble 且有 body")
    footer = bubble.get("footer") or {}
    acts = [c.get("action") or {} for c in footer.get("contents") or []]
    if not any(a.get("type") == "uri" and str(a.get("uri", "")).startswith("https://") for a in acts):
        raise ValueError("footer 必須有一個 https 的開啟連結")
    return True


def _api(token, path, data=None, content_type="application/json", opener=urllib.request.urlopen):
    """LINE Messaging API 呼叫（只有 --create 會走到這裡）。token 只用在 header，不印出、不存檔。"""
    req = urllib.request.Request(API + path, method="POST",
                                 data=json.dumps(data).encode() if data is not None else b"",
                                 headers={"Authorization": f"Bearer {token}", "Content-Type": content_type})
    try:
        with opener(req, timeout=30) as r:
            raw = r.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"LINE API {path} 回 HTTP {e.code}") from e


def create_rich_menu(token, menu, image_path=None, set_default=False, opener=urllib.request.urlopen):
    """建立 rich menu（回傳 richMenuId）。image_path 有給就上傳 PNG 選單圖；
    set_default=True 就設為預設選單。token 由呼叫端從環境變數傳入。"""
    validate_rich_menu(menu)
    created = _api(token, "/richmenu", menu, opener=opener)
    menu_id = created.get("richMenuId")
    if not menu_id:
        raise RuntimeError("LINE 沒有回傳 richMenuId")
    if image_path:
        with open(image_path, "rb") as f:
            body = f.read()
        if not body.startswith(b"\x89PNG"):
            raise ValueError("選單圖必須是 PNG")
        req = urllib.request.Request(f"{DATA_API}/richmenu/{menu_id}/content", method="POST", data=body,
                                     headers={"Authorization": f"Bearer {token}", "Content-Type": "image/png"})
        try:
            with opener(req, timeout=30) as r:
                r.read()
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"上傳選單圖回 HTTP {e.code}") from e
    if set_default:
        _api(token, f"/user/all/richmenu/{menu_id}", {}, opener=opener)
    return menu_id


SAMPLE_REGIONS = [
    {"name": "北、桃", "lo": 18, "hi": 22, "pops": [30, 40, 20], "phrase": "涼爽舒適"},
    {"name": "竹、苗", "lo": 19, "hi": 24, "pops": [20, 20, 10], "phrase": "舒適溫暖"},
    {"name": "中～嘉", "lo": 21, "hi": 28, "pops": [0, 0, 10], "phrase": "溫暖舒適"},
    {"name": "南高屏", "lo": 22, "hi": 29, "pops": [0, 0, 10], "phrase": "溫暖舒適"},
    {"name": "基、宜", "lo": 18, "hi": 20, "pops": [90, 90, 90], "phrase": "有雨濕涼"},
    {"name": "花、東", "lo": 22, "hi": 24, "pops": [20, 30, 20], "phrase": "涼爽舒適"},
]


def main(argv=None, env=os.environ):
    p = argparse.ArgumentParser(description="LINE rich menu／早報 Flex Message（P2-3）")
    p.add_argument("--site-url", default=SITE_URL)
    p.add_argument("--dry-run", action="store_true", help="只印出並驗證 JSON，不碰網路、不需要 token")
    p.add_argument("--create", action="store_true", help="真的呼叫 LINE API 建立 rich menu（需 --image）")
    p.add_argument("--image", help="rich menu 圖片（PNG，2500x1686）")
    p.add_argument("--set-default", action="store_true", help="建立後設為預設選單（需搭配 --create）")
    args = p.parse_args(argv)
    menu = build_rich_menu(args.site_url)
    validate_rich_menu(menu)
    flex = build_flex_morning("範例日期", SAMPLE_REGIONS, args.site_url)
    validate_flex(flex)
    if args.dry_run:
        print("=== rich_menu ===")
        print(json.dumps(menu, ensure_ascii=False, indent=2))
        print("=== flex_morning（範例資料，不是當天真實預報）===")
        print(json.dumps(flex, ensure_ascii=False, indent=2))
        return 0
    if args.create:
        token = env.get("LINE_CHANNEL_ACCESS_TOKEN", "").strip()
        if not token:
            print("缺少環境變數 LINE_CHANNEL_ACCESS_TOKEN（請設在 GitHub Actions secrets，不要寫進檔案）",
                  file=sys.stderr)
            return 2
        if not args.image:
            print("--create 需要 --image（PNG 選單圖，2500x1686）", file=sys.stderr)
            return 2
        menu_id = create_rich_menu(token, menu, args.image, args.set_default)
        print(f"richMenuId={menu_id}" + ("（已設為預設選單）" if args.set_default else ""))
        return 0
    p.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
