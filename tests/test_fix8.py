import os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import warning_charts as wc

HOME = [{"date": f"2026-12-{17+i}", "lo": lo, "hi": hi, "pop": pop}
        for i, (lo, hi, pop) in enumerate([(18,24,30),(18,26,20),(13,23,90),
                                           (10,14,90),(10,15,None),(11,21,None),(13,25,None)])]
RD = [(name, [{"date": HOME[i]["date"], "lo": 15, "hi": 22, "pop": 70} for i in range(4)]
       + [{"date": HOME[i]["date"], "lo": None, "hi": None, "pop": None} for i in range(4,7)])
      for name in ("北、桃","竹、苗","中～屏","基、宜","花、東")]

class TestFix8(unittest.TestCase):
    def test_render_curve(self):
        try:
            import PIL  # noqa
        except ImportError:
            self.skipTest("缺 Pillow")
        with tempfile.TemporaryDirectory() as td:
            a = os.path.join(td, "c.jpg")
            self.assertTrue(wc.render_curve(a, HOME, RD, "12/17 產圖"))
            self.assertGreater(os.path.getsize(a), 10000)

    def test_render_short_data_fails_soft(self):
        self.assertFalse(wc.render_curve("/tmp/x.jpg", HOME[:2], RD, "s"))

    def test_series_aligns_by_date(self):
        shifted = [(n, [{"date": f"2026-12-{d}", "lo": d, "hi": d + 5, "pop": 0}
                        for d in range(18, 22)]) for n, _ in RD]
        self.assertEqual(wc._series(shifted, HOME)[0][2][1], (18, 23))

if __name__ == "__main__":
    unittest.main()
