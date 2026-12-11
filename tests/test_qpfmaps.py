import os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import fetch

META = b'{"cwaopendata":{"dataset":{"resource":{"ProductURL":"https://example.invalid/a.png"}}}}'
PNG = b"\x89PNG\r\n"


class QpfMaps(unittest.TestCase):
    def run_maps(self, get, **kw):
        with tempfile.TemporaryDirectory() as d:
            return fetch.qpf_maps("k", d, get=get, **kw)

    def test_all_ok(self):
        out = self.run_maps(lambda u: META if "opendataapi" in u else PNG)
        self.assertEqual([m["file"] for m in out], [f"qpf/{i}.png" for i in range(4)])

    def test_one_fails_others_kept(self):
        def get(u):
            if "F-C0035-017" in u:
                raise RuntimeError("下載失敗 404")
            return META if "opendataapi" in u else PNG
        self.assertEqual(len(self.run_maps(get)), 3)

    def test_not_image_raises_without_key(self):
        with self.assertRaises(RuntimeError) as c:
            self.run_maps(lambda u: META if "opendataapi" in u else b"<html>")
        self.assertNotIn("Authorization", str(c.exception))

    def test_maps_carry_group(self):
        out = self.run_maps(lambda u: META if "opendataapi" in u else PNG)
        self.assertEqual([m["group"] for m in out], ["12h"] * 4)
        self.assertEqual([m["label"] for m in out],
                         ["0–12 小時", "12–24 小時", "24–36 小時", "36–48 小時"])

    def test_6h_unconfirmed_by_default(self):
        # 逐 6 小時編號未確認前，QPF_MAPS_6H 必須是空的：不能憑空猜編號上線。
        self.assertEqual(fetch.QPF_MAPS_6H, [])
        self.assertEqual([m["dataset"] for m in fetch.QPF_MAPS_12H],
                         ["F-C0035-015", "F-C0035-017", "F-C0035-023", "F-C0035-024"])

    def test_6h_entry_keeps_12h_files_first(self):
        fetch.QPF_MAPS_6H = [{"dataset": "F-C0035-999", "label": "0–6 小時", "group": "6h"}]
        try:
            out = self.run_maps(lambda u: META if "opendataapi" in u else PNG)
        finally:
            fetch.QPF_MAPS_6H = []
        self.assertEqual([m["file"] for m in out],
                         [f"qpf/{i}.png" for i in range(5)])
        self.assertEqual(out[-1]["group"], "6h")

    def test_time_budget(self):
        t = iter(range(0, 1000, 100))
        with self.assertRaises(RuntimeError):
            self.run_maps(lambda u: META, budget=60, clock=lambda: next(t))


if __name__ == "__main__":
    unittest.main()
