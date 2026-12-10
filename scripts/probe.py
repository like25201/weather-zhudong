#!/usr/bin/env python3
"""一次性診斷：找氣象署有沒有 6 小時／更短時的降雨預報資料。只印資料集清單與公開圖檔狀態，不印授權碼。
用法: CWA_API_KEY=... python scripts/probe.py"""
import os, re, sys, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor

FILEAPI = "https://opendata.cwa.gov.tw/fileapi/v1/opendataapi/"
DATASETS = ([f"F-C0035-{n:03d}" for n in range(1, 31)] + [f"F-B0046-{n:03d}" for n in range(1, 6)]
            + [f"F-C0041-{n:03d}" for n in range(1, 4)] + [f"O-A0040-{n:03d}" for n in range(1, 6)]
            + [f"O-A0058-{n:03d}" for n in range(1, 9)] + ["O-A0059-001", "O-B0045-001"])
IMAGES = ([f"https://www.cwa.gov.tw/Data/fcst_img/QPF_ChFcstPrecip_6_{h:02d}.jpg" for h in range(6, 49, 6)]
          + [f"https://www.cwa.gov.tw/Data/fcst_img/QPF_ChFcstPrecip_12_{h:02d}.jpg" for h in range(12, 49, 12)])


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


def main():
    key = os.environ.get("CWA_API_KEY", "").strip()
    if not key:
        sys.exit("缺少環境變數 CWA_API_KEY")
    with ThreadPoolExecutor(6) as ex:
        for line in ex.map(lambda d: one(d, key), DATASETS):
            print("探測資料集", line)
        for line in ex.map(image, IMAGES):
            print("探測圖檔", line)


if __name__ == "__main__":
    main()
