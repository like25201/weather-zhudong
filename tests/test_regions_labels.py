"""區名與刻度：早報區名新舊不一致要留警告；100% 柱不與刻度字黏在一起（渲染不崩潰）。"""
import io, os, sys, tempfile, unittest, contextlib
from datetime import datetime
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import cooldown, fetch, morning, richmenu

try:
    import PIL  # noqa
    HAS_PIL = True
except Exception:
    HAS_PIL = False


class RegionNames(unittest.TestCase):
    def test_richmenu_sample_uses_current_region_names(self):
        self.assertEqual([r["name"] for r in richmenu.SAMPLE_REGIONS], [n for n, _ in morning.REGIONS])

    def test_cooldown_warns_on_unknown_old_names(self):
        tmp = tempfile.mkdtemp()
        md, sd, out = (os.path.join(tmp, n) for n in ("m", "s", "o"))
        for d in (md, sd, out):
            os.makedirs(d)
        now = datetime(2026, 12, 13, 17, 40, tzinfo=fetch.TPE)
        morning.dump(os.path.join(md, "state.json"), {"date": "2026-12-13", "regs": [{"name": "北～苗", "lo": 18, "hi": 26}],
                                                   "next_regs": [{"name": "竹、苗", "lo": 17, "hi": 22, "pops": [None] * 3, "wx": []}],
                                                   "regs_made": "2026-12-13T05:40:00+08:00"})
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            try:
                cooldown.build(out, sd, md, now, "preview", draw=lambda *a, **k: None)
            except Exception as e:   # 後續流程缺資料可能出錯；本測試只看警告有沒有先印出
                print("後續例外", type(e).__name__)
        self.assertIn("轉涼提示警告", buf.getvalue())


class Ticks(unittest.TestCase):
    @unittest.skipUnless(HAS_PIL and os.path.exists("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc")
                         and os.path.exists("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"), "沒有 Pillow 或字型")
    def test_render_with_100_percent_bars(self):
        regs = morning.regions({})
        for r in regs:
            r.update(lo=18, hi=26, pops=[100, 50, 100], wx=["雨"])
        p = os.path.join(tempfile.mkdtemp(), "x.jpg")
        morning.render(p, datetime(2026, 12, 13, 6, tzinfo=fetch.TPE), regs, "x")
        self.assertGreater(os.path.getsize(p), 10000)


if __name__ == "__main__":
    unittest.main()
