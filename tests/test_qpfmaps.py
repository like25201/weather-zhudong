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

    def test_time_budget(self):
        t = iter(range(0, 1000, 100))
        with self.assertRaises(RuntimeError):
            self.run_maps(lambda u: META, budget=60, clock=lambda: next(t))


if __name__ == "__main__":
    unittest.main()
