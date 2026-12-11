#!/usr/bin/env python3
"""一次性診斷：找氣象署有沒有 6 小時／更短時的降雨預報資料。只印資料集清單與公開圖檔狀態，不印授權碼。
用法: CWA_API_KEY=... python scripts/probe.py"""
import hashlib, os, re, struct, sys, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor

FILEAPI = "https://opendata.cwa.gov.tw/fileapi/v1/opendataapi/"
DATASETS = ([f"F-C0035-{n:03d}" for n in range(1, 31)] + [f"F-B0046-{n:03d}" for n in range(1, 6)]
            + [f"F-C0041-{n:03d}" for n in range(1, 4)] + [f"O-A0040-{n:03d}" for n in range(1, 6)]
            + [f"O-A0058-{n:03d}" for n in range(1, 9)] + ["O-A0059-001", "O-B0045-001"])
# 注意：氣象署 QPF 頁現行型式是 .png 加 ?T= 快取參數，舊的 .jpg 不帶參數會 404，
# 所以這裡改用 .png?T=<現在時間戳> 探測（只做 HEAD，不下載、不當正式來源）。
import datetime as _dt
_T = _dt.datetime.now(_dt.timezone(_dt.timedelta(hours=8))).strftime("%Y%m%d%H%M")
IMAGES = ([f"https://www.cwa.gov.tw/Data/fcst_img/QPF_ChFcstPrecip_6_{h:02d}.png?T={_T}" for h in range(6, 49, 6)]
          + [f"https://www.cwa.gov.tw/Data/fcst_img/QPF_ChFcstPrecip_12_{h:02d}.png?T={_T}" for h in range(12, 49, 12)]
          # 3h 也要探：2026-12-11 證實站上 3h 圖是 2026/10/24 的舊檔，
          # 只看「存在」不夠，要看 image() 印的 Last-Modified（更新=）新不新。
          + [f"https://www.cwa.gov.tw/Data/fcst_img/QPF_ChFcstPrecip_3_{h:02d}.png?T={_T}" for h in range(3, 13, 3)])


def grab(url, method="GET", limit=6000):
    req = urllib.request.Request(url, method=method, headers={"User-Agent": "weather-zhudong-probe"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return r.status, dict(r.headers), r.read(limit) if method == "GET" else b""


def one(dataset, key):
    q = urllib.parse.urlencode({"Authorization": key, "downloadType": "WEB", "format": "JSON"})
    try:
        status, _, body = grab(FILEAPI + dataset + "?" + q)
    except Exception as e:                      # 不可印出 url（含授權碼）
        return f"{dataset} 失敗 {getattr(e, 'code', type(e).__name__)}"
    text = body.decode("utf-8-sig", "replace")
    pick = lambda name: (re.search(name + r'["\']?\s*[>:]\s*["\']?([^"<,]{1,60})', text, re.I) or [None, "-"])[1]
    urls = [u.split("?")[0] for u in re.findall(r'https?://[^"<\s\\]+', text)[:2] if "Authorization" not in u.split("?")[0]]
    return f"{dataset} {status} 說明={pick('datasetDescription')} 格式={pick('MimeType')} 時間={pick('DateTime')} 網址={urls}"


def image(url):
    try:
        status, h, _ = grab(url, "HEAD")
        return f"{url.rsplit('/', 1)[1]} {status} 大小={h.get('Content-Length', '?')} 更新={h.get('Last-Modified', '?')}"
    except Exception as e:
        return f"{url.rsplit('/', 1)[1]} 失敗 {getattr(e, 'code', type(e).__name__)}"


def dims(b):
    """PNG／JPEG 圖寬高（不靠 Pillow）；認不出回 '?'。"""
    if b[:4] == b"\x89PNG" and len(b) >= 24:
        return "%dx%d" % struct.unpack(">II", b[16:24])
    if b[:3] == b"\xff\xd8\xff":
        i = 2
        while i + 9 < len(b):
            if b[i] != 0xFF:
                i += 1
                continue
            m = b[i + 1]
            if 0xC0 <= m <= 0xCF and m not in (0xC4, 0xC8, 0xCC):
                h, w = struct.unpack(">HH", b[i + 5:i + 9])
                return f"{w}x{h}"
            i += 2 + struct.unpack(">H", b[i + 2:i + 4])[0]
    return "?"


def fingerprint(url):
    """完整下載一張圖，回 (大小, 指紋前 12 碼, 寬x高)。公開圖與 S3 檔都不含授權碼。"""
    try:
        _, _, b = grab(url, "GET", 20_000_000)
        return len(b), hashlib.sha256(b).hexdigest()[:12], dims(b)
    except Exception as e:
        return None, getattr(e, "code", type(e).__name__), "?"


def content_probe(key):
    """把 F-C0035 裡有圖檔網址的資料集實際下載，和公開 6／12 小時圖比對內容指紋。"""
    ours = {}
    for n in range(1, 31):
        d = f"F-C0035-{n:03d}"
        q = urllib.parse.urlencode({"Authorization": key, "downloadType": "WEB", "format": "JSON"})
        try:
            _, _, body = grab(FILEAPI + d + "?" + q)
        except Exception:
            continue
        urls = [u for u in re.findall(r'https?://[^"<\s\\]+', body.decode("utf-8-sig", "replace")) if "Authorization" not in u]
        if urls:
            ours[d] = urls[0].split("?")[0]
    pub = {u.rsplit("/", 1)[1].split("?")[0]: u for u in IMAGES}
    with ThreadPoolExecutor(6) as ex:
        a = dict(zip(ours, ex.map(fingerprint, ours.values())))
        b = dict(zip(pub, ex.map(fingerprint, pub.values())))
    for d, (size, h, wh) in a.items():
        print("內容比對 資料集", d, "大小=", size, "指紋=", h, "尺寸=", wh)
    for name, (size, h, wh) in b.items():
        same = [d for d, v in a.items() if v[1] == h and size]
        print("內容比對 公開圖", name, "大小=", size, "指紋=", h, "尺寸=", wh, "與資料集相同=", same or "無")


def main():
    key = os.environ.get("CWA_API_KEY", "").strip()
    if not key:
        sys.exit("缺少環境變數 CWA_API_KEY")
    found = []
    with ThreadPoolExecutor(6) as ex:
        for line in ex.map(lambda d: one(d, key), DATASETS):
            print("探測資料集", line)
            # 把描述提到定量降水／QPF 的資料集挑出來，方便填入 fetch.py 的 QPF_MAPS_6H；
            # 只看描述文字比對，編號仍要人工核對「6 小時」與時段後再填，不要只看關鍵字就啟用。
            if any(k in line for k in ("定量降水", "QPF", "降水預報")):
                found.append(line)
        for line in ex.map(image, IMAGES):
            print("探測圖檔", line)
    content_probe(key)
    print("=== 摘要：描述提到定量降水／QPF 的資料集（請人工核對 6 小時與時段再填入 QPF_MAPS_6H）===")
    for line in found or ["（無）"]:
        print(line)
    print("=== 摘要結束：6h 公開圖若全數 200，代表該報別的 6 小時圖已發布；正式站仍走 File API 下載自架，不要 hotlink ===")


if __name__ == "__main__":
    main()
