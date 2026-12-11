"""P2-2：逐 3 小時 QPF（僅颱風／大規模豪雨期間）走氣象署網站公開圖，
與 B 方案 6h 同一機制（scripts/fetch.py qpf_public_3h）。

網址樣式取自審查報告 §3 方案 B（QPF 頁 JS pattern）：
  https://www.cwa.gov.tw/Data/fcst_img/QPF_ChFcstPrecip_3_03.png … _3_12.png
2026-12-11 本次嘗試 browser.open 一張 3h PNG：service_status 200，
但「沒有可抽取的文字」——二進位 PNG 本來就抽不出文字，不算即時驗證。
真正的驗證是部署後第一輪 Actions 日誌（見 README）。
平日圖不存在 → 回 []，12h／6h 不受影響。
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

PNG = b"\x89PNG" + b"x" * 30000
META = b'{"cwaopendata":{"dataset":{"resource":{"ProductURL":"https://example.invalid/a.png"}}}}'


def tile(path, color, size=(200, 240)):
    Image.new("RGB", size, color).save(path, "PNG")


class Public3h(unittest.TestCase):
    def run_pub(self, get, **kw):
        with tempfile.TemporaryDirectory() as d:
            out = fetch.qpf_public_3h(d, get=get, **kw)
            files = sorted(os.listdir(os.path.join(d, "qpf"))) if os.path.exists(os.path.join(d, "qpf")) else []
            return out, files

    def test_all_4_ok(self):
        out, files = self.run_pub(lambda u: PNG)
        self.assertEqual(len(out), 4)
        self.assertEqual([m["file"] for m in out], [f"qpf/3h-{i}.png" for i in range(4)])
        self.assertEqual(files, [f"3h-{i}.png" for i in range(4)])
        self.assertEqual([m["label"] for m in out],
                         ["0–3 小時", "3–6 小時", "6–9 小時", "9–12 小時"])
        self.assertTrue(all(m["group"] == "3h" and m["source"] == "public" for m in out))
        seen = []
        with tempfile.TemporaryDirectory() as d:
            fetch.qpf_public_3h(d, get=lambda u: seen.append(u) or PNG)
        self.assertEqual(len(seen), 4)
        self.assertTrue(all("QPF_ChFcstPrecip_3_" in u and u.startswith("https://www.cwa.gov.tw/Data/fcst_img/")
                            and "?T=" in u for u in seen))
        self.assertEqual(sorted(int(u.split("_3_")[1].split(".")[0]) for u in seen), [3, 6, 9, 12])

    def test_one_hour_fails_others_kept(self):
        def get(u):
            if "_3_09.png" in u:
                raise RuntimeError("下載失敗 404")
            return PNG
        out, files = self.run_pub(get)
        self.assertEqual(len(out), 3)
        self.assertNotIn("3h-2.png", files)   # 09 小時是第 3 張（i=2）

    def test_non_png_and_tiny_rejected(self):
        out, files = self.run_pub(lambda u: b"<html>not an image</html>")
        self.assertEqual((out, files), ([], []))
        out, files = self.run_pub(lambda u: b"\x89PNG" + b"x" * 5000)
        self.assertEqual((out, files), ([], []))

    def test_all_fail_returns_empty_not_raise(self):
        # 平日正常情況：3h 圖根本不存在，靜默回 []，不擋部署、不影響 12h／6h。
        out, files = self.run_pub(lambda u: (_ for _ in ()).throw(RuntimeError("下載失敗 404")))
        self.assertEqual((out, files), ([], []))

    def test_morning_rain_map_still_uses_12h(self):
        merged = ([{"label": "0–12 小時", "file": "qpf/0.png", "issued": "2026-12-11T10:59:47+08:00",
                    "group": "12h", "source": "fileapi"}]
                  + [{"label": f"{a}–{b} 小時", "file": f"qpf/3h-{i}.png", "issued": None,
                      "group": "3h", "source": "public"}
                     for i, (a, b) in enumerate([(0, 3), (3, 6), (6, 9), (9, 12)])])
        with tempfile.TemporaryDirectory() as d:
            morning.dump(os.path.join(d, "typhoon.json"), {"maps": {"data": merged}})
            path, issued, fresh = morning.rain_map(d, datetime(2026, 12, 11, 6, 0, tzinfo=fetch.TPE))
        self.assertEqual(path, os.path.join(d, "qpf/0.png"))
        self.assertTrue(fresh)


@unittest.skipUnless(HAS_PIL, "沒有 Pillow")
class MergeAndComposite3h(unittest.TestCase):
    def test_merge_16_entries_and_4_composites(self):
        with tempfile.TemporaryDirectory() as d:
            maps12 = fetch.qpf_maps("k", d, get=lambda u: META if "opendataapi" in u else b"\x89PNG\r\n")
            pub6 = fetch.qpf_public_6h(d, get=lambda u: PNG)
            pub3 = fetch.qpf_public_3h(d, get=lambda u: PNG)
            merged = maps12 + pub6 + pub3
            self.assertEqual(len(merged), 16)
            self.assertEqual(len({m["file"] for m in merged}), 16)   # 檔名不重複
            self.assertEqual([m["group"] for m in merged], ["12h"] * 4 + ["6h"] * 8 + ["3h"] * 4)
            for i, m in enumerate(merged):
                tile(os.path.join(d, m["file"]), ["#2244AA", "#228844", "#AA8822", "#AA2222"][i % 4])
            out = composite.build_composites(d, merged)
            self.assertEqual([o["file"] for o in out],
                             ["qpf/composite-12h.png", "qpf/composite-6h-0-24.png",
                              "qpf/composite-6h-24-48.png", "qpf/composite-3h.png"])
            self.assertEqual(out[-1]["group"], "3h")

    def test_partial_3h_skips_only_that_composite(self):
        with tempfile.TemporaryDirectory() as d:
            maps12 = fetch.qpf_maps("k", d, get=lambda u: META if "opendataapi" in u else b"\x89PNG\r\n")
            pub3 = fetch.qpf_public_3h(d, get=lambda u: PNG if "_3_12.png" not in u
                                       else (_ for _ in ()).throw(RuntimeError("404")))
            merged = maps12 + pub3
            self.assertEqual(len(pub3), 3)
            for i, m in enumerate(merged):
                tile(os.path.join(d, m["file"]), ["#2244AA", "#228844"][i % 2])
            out = composite.build_composites(d, merged)
            self.assertEqual([o["file"] for o in out], ["qpf/composite-12h.png"])


if __name__ == "__main__":
    unittest.main()
