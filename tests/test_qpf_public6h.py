"""B 方案：逐 6 小時 QPF 改走氣象署網站公開圖（scripts/fetch.py qpf_public_6h）。

來源：https://www.cwa.gov.tw/Data/fcst_img/QPF_ChFcstPrecip_6_06.png … _6_48.png，
Actions 下載後存成站內 qpf/6h-0.png..7.png，前端永不 hotlink。
A 診斷已確認失敗：F-C0035-006–013 只是 230×185 縮圖，QPF_MAPS_6H 必須維持 []，
本檔不碰 File API 編號。
"""
import json, os, sys, tempfile, unittest
from datetime import datetime
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import composite, fetch, morning

try:
    from PIL import Image
    HAS_PIL = True
except Exception:  # 半安裝的 Pillow 也算沒有，跳過而非硬失敗
    HAS_PIL = False

# 夠大的假 PNG（> 20_000 bytes）：qpf_public_6h 只認 PNG magic＋大小，不解圖。
PNG = b"\x89PNG" + b"x" * 30000
META = b'{"cwaopendata":{"dataset":{"resource":{"ProductURL":"https://example.invalid/a.png"}}}}'


def tile(path, color, size=(200, 240)):
    Image.new("RGB", size, color).save(path, "PNG")


class Public6h(unittest.TestCase):
    def run_pub(self, get, **kw):
        with tempfile.TemporaryDirectory() as d:
            out = fetch.qpf_public_6h(d, get=get, **kw)
            files = sorted(os.listdir(os.path.join(d, "qpf"))) if os.path.exists(os.path.join(d, "qpf")) else []
            return out, files

    def test_all_8_ok(self):
        out, files = self.run_pub(lambda u: PNG)
        self.assertEqual(len(out), 8)
        self.assertEqual([m["file"] for m in out], [f"qpf/6h-{i}.png" for i in range(8)])
        self.assertEqual(files, [f"6h-{i}.png" for i in range(8)])
        self.assertEqual([m["label"] for m in out],
                         ["0–6 小時", "6–12 小時", "12–18 小時", "18–24 小時",
                          "24–30 小時", "30–36 小時", "36–42 小時", "42–48 小時"])
        self.assertTrue(all(m["group"] == "6h" and m["source"] == "public" for m in out))
        # 抓的網址就是公開圖樣式（含 ?T= 快取參數），不是 File API。
        seen = []
        with tempfile.TemporaryDirectory() as d:
            fetch.qpf_public_6h(d, get=lambda u: seen.append(u) or PNG)
        self.assertEqual(len(seen), 8)
        self.assertTrue(all("QPF_ChFcstPrecip_6_" in u and u.startswith("https://www.cwa.gov.tw/Data/fcst_img/")
                            and "?T=" in u for u in seen))
        self.assertEqual(sorted(int(u.split("_6_")[1].split(".")[0]) for u in seen),
                         [6, 12, 18, 24, 30, 36, 42, 48])

    def test_one_hour_fails_others_kept(self):
        def get(u):
            if "_6_18.png" in u:
                raise RuntimeError("下載失敗 404")
            return PNG
        out, files = self.run_pub(get)
        self.assertEqual(len(out), 7)
        self.assertNotIn("6h-2.png", files)   # 18 小時是第 3 張（i=2）
        self.assertEqual([m["label"] for m in out][2], "18–24 小時")

    def test_non_png_rejected(self):
        out, files = self.run_pub(lambda u: b"<html>not an image</html>")
        self.assertEqual(out, [])
        self.assertEqual(files, [])

    def test_tiny_file_rejected(self):
        # 230×185 縮圖等級的小檔（< 20_000 bytes）必須擋下，不能存成預報圖。
        out, files = self.run_pub(lambda u: b"\x89PNG" + b"x" * 5000)
        self.assertEqual(out, [])
        self.assertEqual(files, [])
        # 只有一張特別小：其他 7 張照常保留。
        def get(u):
            return b"\x89PNG" + b"x" * 100 if "_6_30.png" in u else PNG
        out, files = self.run_pub(get)
        self.assertEqual(len(out), 7)
        self.assertNotIn("6h-4.png", files)

    def test_all_fail_returns_empty_not_raise(self):
        out, files = self.run_pub(lambda u: (_ for _ in ()).throw(RuntimeError("下載失敗 500")))
        self.assertEqual(out, [])
        self.assertEqual(files, [])

    def test_6h_fileapi_list_stays_empty(self):
        # A 已失敗：QPF_MAPS_6H 絕對不能被 B 順手填上 006–013。
        self.assertEqual(fetch.QPF_MAPS_6H, [])

    def test_morning_rain_map_still_uses_12h(self):
        # 合併後（12h 在前、6h 在後），早報雨量圖仍精確取 "0–12 小時"，不是 "0–6 小時"。
        merged = ([{"label": "0–12 小時", "file": "qpf/0.png", "issued": "2026-12-11T10:59:47+08:00",
                    "group": "12h", "source": "fileapi"}]
                  + [{"label": f"{a}–{b} 小時", "file": f"qpf/6h-{i}.png", "issued": None,
                      "group": "6h", "source": "public"}
                     for i, (a, b) in enumerate([(0, 6), (6, 12), (12, 18), (18, 24),
                                                 (24, 30), (30, 36), (36, 42), (42, 48)])])
        with tempfile.TemporaryDirectory() as d:
            morning.dump(os.path.join(d, "typhoon.json"), {"maps": {"data": merged}})
            path, issued, fresh = morning.rain_map(d, datetime(2026, 12, 11, 6, 0, tzinfo=fetch.TPE))
        self.assertEqual(path, os.path.join(d, "qpf/0.png"))
        self.assertTrue(fresh)


@unittest.skipUnless(HAS_PIL, "沒有 Pillow")
class MergeAndComposite(unittest.TestCase):
    def test_merge_12_entries_and_3_composites(self):
        # 12h（File API 假回應）＋公開 6h＝12 筆、檔名不重複、12h 在前；
        # 用真 Pillow 小圖寫進那些路徑後，P1 併圖應產出 3 張（含兩張 6h）。
        with tempfile.TemporaryDirectory() as d:
            maps12 = fetch.qpf_maps("k", d, get=lambda u: META if "opendataapi" in u else b"\x89PNG\r\n")
            self.assertTrue(all(m["source"] == "fileapi" for m in maps12))
            pub = fetch.qpf_public_6h(d, get=lambda u: PNG)
            merged = maps12 + pub
            self.assertEqual(len(merged), 12)
            self.assertEqual([m["file"] for m in merged],
                             [f"qpf/{i}.png" for i in range(4)] + [f"qpf/6h-{i}.png" for i in range(8)])
            self.assertEqual([m["group"] for m in merged], ["12h"] * 4 + ["6h"] * 8)
            for i, m in enumerate(merged):
                tile(os.path.join(d, m["file"]),
                     ["#2244AA", "#228844", "#AA8822", "#AA2222"][i % 4])
            out = composite.build_composites(d, merged)
            self.assertEqual([o["file"] for o in out],
                             ["qpf/composite-12h.png", "qpf/composite-6h-0-24.png",
                              "qpf/composite-6h-24-48.png"])

    def test_public_6h_partial_group_skips_that_group_only(self):
        # 公開 6h 只拿到 0–24h 一組：併圖只產該組，24–48h 組跳過，12h 不受影響。
        with tempfile.TemporaryDirectory() as d:
            maps12 = fetch.qpf_maps("k", d, get=lambda u: META if "opendataapi" in u else b"\x89PNG\r\n")
            pub = fetch.qpf_public_6h(d, get=lambda u: PNG if "_6_30.png" not in u and "_6_36.png" not in u
                                      and "_6_42.png" not in u and "_6_48.png" not in u
                                      else (_ for _ in ()).throw(RuntimeError("404")))
            merged = maps12 + pub
            self.assertEqual(len(pub), 4)
            for i, m in enumerate(merged):
                tile(os.path.join(d, m["file"]), ["#2244AA", "#228844", "#AA8822", "#AA2222"][i % 4])
            out = composite.build_composites(d, merged)
            self.assertEqual([o["file"] for o in out],
                             ["qpf/composite-12h.png", "qpf/composite-6h-0-24.png"])


if __name__ == "__main__":
    unittest.main()
