"""公開 QPF 圖新舊驗證（scripts/fetch.py _qpf_public）與 workflow 測試順序。

背景：2026-12-11 證實氣象署網站上的 3h 公開圖是 2026/10/24 17:30 的舊檔
（警報期後未更新、舊檔一直留著），舊版下載只驗 PNG 與大小，攔不到舊圖，
前端的 issued 又是 None，連 24 小時過濾也攔不到。修正後以下載時的
Last-Modified 驗新舊，超過 PUBLIC_MAX_AGE_HOURS（12）就跳過。
測試全部用假 getter 與固定時間，不需連網、不依賴 Pillow／字型。
"""
import os, sys, tempfile, unittest
from datetime import datetime, timedelta, timezone
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import fetch

PNG = b"\x89PNG\r\n" + b"x" * 30000
NOW = datetime(2026, 12, 11, 15, 0, tzinfo=timezone.utc)
FRESH = NOW - timedelta(hours=1)                    # 1 小時前更新：新鮮
STALE = datetime(2026, 10, 24, 9, 30, tzinfo=timezone.utc)  # 2026/10/24 17:30+08:00：舊檔
NOW_FN = lambda: NOW


def getter(lm):
    """回 (body, last_modified) 的假 getter；lm=None 表示伺服器沒給標頭。"""
    return lambda u: (PNG, lm)


def bare_getter(u):
    """舊寫法假 getter：只回 bytes（相容性測試用）。"""
    return PNG


class Freshness(unittest.TestCase):
    def tmpdir(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        return d.name

    def run_6h(self, get, **kw):
        d = self.tmpdir()
        return d, fetch.qpf_public_6h(d, get=get, now_fn=NOW_FN, **kw)

    def run_3h(self, get, **kw):
        d = self.tmpdir()
        return d, fetch.qpf_public_3h(d, get=get, now_fn=NOW_FN, **kw)

    def test_fresh_accepted_with_issued(self):
        # 新鮮的圖：8 張全收，issued = Last-Modified 轉 +08:00。
        d, out = self.run_6h(getter(FRESH))
        self.assertEqual(len(out), 8)
        self.assertEqual(out[0]["issued"], "2026-12-11T22:00:00+08:00")
        self.assertTrue(all(m["issued"] for m in out))
        self.assertTrue(os.path.exists(os.path.join(d, "qpf", "6h-0.png")))

    def test_stale_3h_all_rejected(self):
        # 2026/10/24 的 3h 舊檔：整組跳過、回 []、不丟例外、不寫檔。
        d, out = self.run_3h(getter(STALE))
        self.assertEqual(out, [])
        self.assertEqual(os.listdir(os.path.join(d, "qpf")), [])

    def test_one_stale_hour_others_kept(self):
        # 只有 6–12 小時那張過舊：其餘 7 張照收。
        def get(u):
            return (PNG, STALE) if "_6_12.png" in u else (PNG, FRESH)
        d, out = self.run_6h(get)
        self.assertEqual(len(out), 7)
        self.assertNotIn("6–12 小時", [m["label"] for m in out])

    def test_missing_header_accepted(self):
        # 伺服器沒給 Last-Modified：沿用舊行為，收下、issued 為 None。
        d, out = self.run_3h(getter(None))
        self.assertEqual(len(out), 4)
        self.assertTrue(all(m["issued"] is None for m in out))

    def test_bare_bytes_getter_still_works(self):
        # 舊寫法假 getter（只回 bytes）：相容，不報錯、照收。
        d, out = self.run_6h(bare_getter)
        self.assertEqual(len(out), 8)
        self.assertTrue(all(m["issued"] is None for m in out))

    def test_naive_lastmod_treated_as_utc(self):
        # 沒有時區資訊的 Last-Modified：當 UTC 解讀。
        naive = datetime(2026, 12, 11, 14, 0)
        d, out = self.run_3h(getter(naive))
        self.assertEqual(len(out), 4)
        self.assertEqual(out[0]["issued"], "2026-12-11T22:00:00+08:00")

    def test_stale_local_file_deleted(self):
        # 站內殘留的舊檔：判定過舊時一併刪掉，不讓舊圖留在部署品裡。
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "qpf"))
            stale_path = os.path.join(d, "qpf", "3h-0.png")
            with open(stale_path, "wb") as f:
                f.write(b"old")
            out = fetch.qpf_public_3h(d, get=getter(STALE), now_fn=NOW_FN)
            self.assertEqual(out, [])
            self.assertFalse(os.path.exists(stale_path))

    def test_max_age_boundary(self):
        # 剛好 12 小時：收；超過 12 小時：不收。
        d, out = self.run_6h(getter(NOW - timedelta(hours=12)))
        self.assertEqual(len(out), 8)
        d, out = self.run_6h(getter(NOW - timedelta(hours=12, minutes=1)))
        self.assertEqual(out, [])


class WorkflowOrder(unittest.TestCase):
    def test_install_before_unittest(self):
        # #475 的教訓：Pillow 與字型必須在測試步驟前裝，否則畫圖測試只能跳過。
        # 讀 workflow 檔，確認安裝步驟出現在 unittest 步驟之前。
        root = os.path.join(os.path.dirname(__file__), "..")
        with open(os.path.join(root, ".github", "workflows", "update.yml"),
                  encoding="utf-8") as f:
            text = f.read()
        install = text.find("fonts-noto-cjk")
        test = text.find("python -m unittest discover -s tests")
        self.assertGreater(install, -1, "workflow 找不到安裝字型的步驟")
        self.assertGreater(test, -1, "workflow 找不到測試步驟")
        self.assertLess(install, test, "安裝字型必須在測試步驟之前")
        pillow = text.find("pip install -q pillow")
        self.assertGreater(pillow, -1, "workflow 找不到安裝 Pillow 的步驟")
        self.assertLess(pillow, test, "安裝 Pillow 必須在測試步驟之前")


if __name__ == "__main__":
    unittest.main()
