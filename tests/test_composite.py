"""P1-1 併圖（scripts/composite.py）：12h 有圖能併、缺圖跳過不報錯、6h 條件式。"""
import os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import composite

try:
    from PIL import Image
    HAS_PIL = True
except Exception:  # 半安裝的 Pillow 也算沒有，跳過而非硬失敗
    HAS_PIL = False


def tile(path, color, size=(200, 240)):
    Image.new("RGB", size, color).save(path, "PNG")


MAPS_12H = [
    {"label": "0–12 小時", "file": "qpf/0.png", "issued": "2026-12-11T10:59:47+08:00", "group": "12h"},
    {"label": "12–24 小時", "file": "qpf/1.png", "issued": "2026-12-11T10:59:47+08:00", "group": "12h"},
    {"label": "24–36 小時", "file": "qpf/2.png", "issued": "2026-12-11T10:59:47+08:00", "group": "12h"},
    {"label": "36–48 小時", "file": "qpf/3.png", "issued": "2026-12-11T10:59:47+08:00", "group": "12h"},
]
MAPS_6H = [
    {"label": f"{a}–{b} 小時", "file": f"qpf/6h-{i}.png",
     "issued": "2026-12-11T10:59:47+08:00", "group": "6h"}
    for i, (a, b) in enumerate([(0, 6), (6, 12), (12, 18), (18, 24),
                                (24, 30), (30, 36), (36, 42), (42, 48)])
]


@unittest.skipUnless(HAS_PIL, "沒有 Pillow")
class Composite(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.addCleanup(self.d.cleanup)
        os.makedirs(os.path.join(self.d.name, "qpf"))

    def put(self, maps, colors=None):
        for i, m in enumerate(maps):
            tile(os.path.join(self.d.name, m["file"]),
                 (colors or ["#2244AA", "#228844", "#AA8822", "#AA2222",
                             "#2244AA", "#228844", "#AA8822", "#AA2222"])[i % 8])

    def test_12h_composites_when_present(self):
        self.put(MAPS_12H)
        out = composite.build_composites(self.d.name, MAPS_12H)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["file"], "qpf/composite-12h.png")
        self.assertEqual(out[0]["group"], "12h")
        self.assertEqual(out[0]["kind"], "composite")
        with Image.open(os.path.join(self.d.name, out[0]["file"])) as im:
            self.assertEqual(im.size, (620 * 2 + 8 * 3, 96 + (48 + 744) * 2 + 8 + 56))

    def test_missing_tile_skips_without_error(self):
        # 12h 缺一張：整組跳過，回 []，不丟例外、不產半成品。
        self.put(MAPS_12H[:3])
        self.assertEqual(composite.build_composites(self.d.name, MAPS_12H), [])
        self.assertFalse(os.path.exists(os.path.join(self.d.name, "qpf", "composite-12h.png")))
        # 完全沒有圖也一樣：跳過不報錯。
        self.assertEqual(composite.build_composites(self.d.name, []), [])
        self.assertEqual(composite.build_composites(self.d.name, None), [])

    def test_6h_two_composites_only_when_all_present(self):
        # 6h 8 張齊全 → 兩張併圖（0–24、24–48）＋12h 一張，共 3 張。
        self.put(MAPS_12H + MAPS_6H)
        out = composite.build_composites(self.d.name, MAPS_12H + MAPS_6H)
        self.assertEqual([o["file"] for o in out],
                         ["qpf/composite-12h.png", "qpf/composite-6h-0-24.png",
                          "qpf/composite-6h-24-48.png"])
        self.assertTrue(all(o["group"] == "6h" for o in out[1:]))

    def test_6h_partial_group_skipped(self):
        # 6h 只齊 0–24h 一組：只產該組，24–48h 組跳過，12h 不受影響。
        self.put(MAPS_12H + MAPS_6H[:4])
        out = composite.build_composites(self.d.name, MAPS_12H + MAPS_6H)
        self.assertEqual([o["file"] for o in out],
                         ["qpf/composite-12h.png", "qpf/composite-6h-0-24.png"])

    def test_parse_hours(self):
        self.assertEqual(composite.parse_hours("0–12 小時"), (0, 12))
        self.assertEqual(composite.parse_hours("42-48 小時"), (42, 48))
        self.assertIsNone(composite.parse_hours("併圖版"))
        self.assertIsNone(composite.parse_hours(None))


if __name__ == "__main__":
    unittest.main()
