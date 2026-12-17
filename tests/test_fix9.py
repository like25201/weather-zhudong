"""修正包9：分段雨量地圖（近期版、逐日版）。"""
import os, sys, tempfile, unittest
from datetime import datetime, timedelta
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import fetch
import map_charts as mc

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=fetch.TPE)
DAYS = [{"date": f"2026-12-{d}", "lo": 12, "hi": 20, "pop": p, "wx": ["陰短暫雨"]}
        for d, p in zip(range(17, 24), (30, 20, 90, None, None, None, None))]

def maps(td):
    from PIL import Image
    os.makedirs(os.path.join(td, "qpf"))
    out = []
    for i in range(4):
        Image.new("RGB", (1245, 1500), "white").save(os.path.join(td, f"qpf/{i}.png"))
        out.append({"label": f"{i*12}–{i*12+12} 小時", "file": f"qpf/{i}.png", "group": "12h",
                    "issued": "2026-12-17T04:37:00+08:00" if i == 0 else "2026-12-17T11:01:00+08:00"})
    return out

class TestMaps(unittest.TestCase):
    def setUp(self):
        try:
            mc._font(20)
        except Exception:
            self.skipTest("缺 Pillow 或字型")

    def test_slots_times_and_expiry(self):
        with tempfile.TemporaryDirectory() as td:
            m = maps(td)
            starts = [s.strftime("%d %H") for s, _ in mc.slots(m, td, NOW)]
            self.assertEqual(starts, ["17 08", "17 20", "18 08", "18 20"])
            self.assertEqual(len(mc.slots(m, td, NOW + timedelta(hours=10))), 3)

    def test_render_and_no_maps(self):
        with tempfile.TemporaryDirectory() as td:
            m = maps(td)
            for fn in (mc.render_near, mc.render_daily):
                p = os.path.join(td, fn.__name__ + ".jpg")
                self.assertTrue(fn(p, m, td, DAYS, NOW, "測試"))
                self.assertGreater(os.path.getsize(p), 10000)
                self.assertFalse(fn(p, [], td, DAYS, NOW, "測試"))

if __name__ == "__main__":
    unittest.main()
