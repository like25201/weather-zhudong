"""P2 前端靜態＋node 測試：P2-1 nowcast 文字卡、P2-2 3h chips、P2-4 NCDR 說明卡。"""
import json, os, shutil, subprocess, sys, tempfile, unittest

APP = os.path.join(os.path.dirname(__file__), "..", "site", "app.js")
HTML = os.path.join(os.path.dirname(__file__), "..", "site", "index.html")
CSS = os.path.join(os.path.dirname(__file__), "..", "site", "app.css")

JS = r"""
const fs = require('fs');
const src = fs.readFileSync(process.argv[2], 'utf8');
const nowcastSrc = src.match(/function nowcastCard\([\s\S]*?\n\}/)[0];
const qpfSrc = src.match(/const qpfGroup = [\s\S]*?\n\};/)[0];
eval(nowcastSrc + ';globalThis.nowcastCard = nowcastCard');
eval(qpfSrc + ';globalThis.qpfGroup = qpfGroup');
const out = {};
out.card_ok = nowcastCard({ok:true, time:'2026-12-11T06:00:00+08:00', acc1h:0.5, acc3h:2.3, wet_at:45,
  motion:{speed_kmh:10, conf:0.8},
  card:{label:'雷達外推、非實測', time:'2026-12-11T06:00:00+08:00', headline:'約 45 分鐘後竹東可能開始有雨',
    detail:'0–1 小時累積約 0.5 mm、0–3 小時約 2.3 mm。', verify_csi20:0.62}});
out.card_legacy = nowcastCard({ok:true, time:'2026-12-11T06:00:00+08:00', acc1h:0, acc3h:0, wet_at:null});
out.card_none = nowcastCard({ok:false});
out.card_missing = nowcastCard(null);
out.group_3h = qpfGroup({label:'0–3 小時', group:'3h'});
out.group_3h_inferred = qpfGroup({label:'3–6 小時'});
out.group_6h = qpfGroup({label:'0–6 小時', group:'6h'});
out.group_12h = qpfGroup({label:'0–12 小時', group:'12h'});
console.log(JSON.stringify(out));
"""


class FrontendP2(unittest.TestCase):
    def test_nowcast_card_present(self):
        src = open(APP, encoding="utf-8").read()
        self.assertIn("renderNowcast", src)
        self.assertIn("nowcastCard", src)
        self.assertIn("data/nowcast.json", src)
        self.assertIn("雷達外推、非實測", src)
        html = open(HTML, encoding="utf-8").read()
        self.assertIn('id="nowcast"', html)
        self.assertIn('id="nowcast-body"', html)
        self.assertIn('id="nowcast-src"', html)
        self.assertIn("0–1 小時 / 0–3 小時", html)

    def test_rain_dropdown_has_3h_group(self):
        # P4：3h 不再是獨立一排 chips，而是下拉選單裡的「逐 3 小時」分組。
        src = open(APP, encoding="utf-8").read()
        self.assertIn('"3h": 4', src)
        self.assertIn("逐 3 小時", src)
        html = open(HTML, encoding="utf-8").read()
        self.assertIn('id="qsel"', html)
        self.assertNotIn('id="qchips3"', html)

    def test_ncdr_card(self):
        html = open(HTML, encoding="utf-8").read()
        self.assertIn('id="ncdr-card"', html)
        self.assertIn("https://watch.ncdr.nat.gov.tw/watch_page_rain", html)
        self.assertIn('target="_blank"', html)
        self.assertIn('rel="noopener"', html)
        # 2–6h 分工說明：本站負責什麼、NCDR 負責什麼、什麼時候看哪邊
        self.assertIn("2–6 小時", html)
        self.assertIn("NCDR 落雨小幫手", html)
        self.assertIn("本站負責", html)
        # 只有一個 NCDR 連結（升級原有 pill，不是另加一個重複連結）
        self.assertEqual(html.count("watch.ncdr.nat.gov.tw/watch_page_rain"), 1)
        # 不用 iframe 嵌入
        self.assertNotIn("<iframe", html)
        css = open(CSS, encoding="utf-8").read()
        self.assertIn(".ncdr", css)

    def test_no_3h_fileapi_dataset_guessed(self):
        # 3h 不走 File API、不猜 F-C0035 編號：fetch.py 的 3h 清單只能是公開圖網址。
        import sys
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
        import fetch
        self.assertTrue(all("QPF_ChFcstPrecip_3_" in fetch.QPF_PUBLIC_3H_URL for _ in [0]))
        self.assertEqual([e["group"] for e in fetch.QPF_PUBLIC_3H], ["3h"] * 4)
        self.assertNotIn("dataset", json.dumps(fetch.QPF_PUBLIC_3H, ensure_ascii=False))


@unittest.skipUnless(shutil.which("node"), "沒有 node")
class NowcastJsTest(unittest.TestCase):
    def test_nowcast_card_and_qpf_group_in_node(self):
        with tempfile.TemporaryDirectory() as d:
            js = os.path.join(d, "t.js")
            open(js, "w").write(JS)
            r = subprocess.run(["node", js, APP], capture_output=True, text=True, check=True)
        out = json.loads(r.stdout)
        self.assertEqual(out["card_ok"]["headline"], "約 45 分鐘後竹東可能開始有雨")
        self.assertEqual(out["card_ok"]["label"], "雷達外推、非實測")
        self.assertIn("無明顯降雨", out["card_legacy"]["headline"])
        self.assertIsNone(out["card_none"])
        self.assertIsNone(out["card_missing"])
        self.assertEqual(out["group_3h"], "3h")
        self.assertEqual(out["group_3h_inferred"], "3h")
        self.assertEqual(out["group_6h"], "6h")
        self.assertEqual(out["group_12h"], "12h")


if __name__ == "__main__":
    unittest.main()
