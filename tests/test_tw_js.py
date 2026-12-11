"""換地點的全台粗格點判斷（site/app.js 的 twStats）：用 node 跑，沒有 node 就略過。"""
import json, os, shutil, subprocess, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import radar
from test_radar import grid, NOW

APP = os.path.join(os.path.dirname(__file__), "..", "site", "app.js")
JS = r"""
const fs = require('fs');
const m = fs.readFileSync(process.argv[2], 'utf8').match(/function twStats[\s\S]*?\nfunction qpfView/)[0].replace(/\nfunction qpfView$/, '');
const distKm = (a, b) => { const t = x => x*Math.PI/180, R = 6371, dl = t(b[0]-a[0]), dn = t(b[1]-a[1]);
  const h = Math.sin(dl/2)**2 + Math.cos(t(a[0]))*Math.cos(t(b[0]))*Math.sin(dn/2)**2; return 2*R*Math.asin(Math.sqrt(h)); };
eval(m + ';globalThis.twStats = twStats');
const d = JSON.parse(fs.readFileSync(process.argv[3]));
const out = {};
for (const [k, c, half] of JSON.parse(process.argv[4])) { const s = twStats(d, c, 20, 80, half); out[k] = [s.town, s.max, s.cells.length]; }
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which("node"), "沒有 node")
class T(unittest.TestCase):
    def run_js(self, data, cases):
        with tempfile.TemporaryDirectory() as d:
            open(os.path.join(d, "t.js"), "w").write(JS)
            open(os.path.join(d, "d.json"), "w").write(json.dumps(data))
            r = subprocess.run(["node", os.path.join(d, "t.js"), APP, os.path.join(d, "d.json"), json.dumps(cases)],
                               capture_output=True, text=True, check=True)
        return json.loads(r.stdout)

    def test_rain_here_and_far(self):
        c = radar.coarse_section(grid(-99, spot=(24.75, 121.75, 12)), NOW)
        out = self.run_js(c, [["yilan", [24.75, 121.75], True], ["hsinchu", [24.736, 121.09], True]])
        self.assertEqual(out["yilan"][:2], [12, 12])
        self.assertEqual(out["hsinchu"][:2], [0, 0])

    def test_missing_is_null_not_dry(self):
        c = radar.coarse_section(grid(-99, spot=(24.75, 121.75, 12)), NOW)
        c["v"] = [None] * len(c["v"])
        out = self.run_js(c, [["a", [24.75, 121.75], True], ["b", [24.75, 121.75], False]])
        self.assertEqual(out["a"][:2], [None, None])
        self.assertEqual(out["b"][:2], [None, None])

    def test_half_missing_rule(self):
        c = radar.coarse_section(grid(-99), NOW)
        for k in range(len(c["v"])):                 # 全部缺值再補回一小塊：半數限制 vs 雷達不限制
            c["v"][k] = None
        i = round((24.736 - c["lat0"]) / c["res"]) * c["nx"] + round((121.09 - c["lon0"]) / c["res"])
        c["v"][i] = 5.0
        out = self.run_js(c, [["strict", [24.736, 121.09], True], ["radar", [24.736, 121.09], False]])
        self.assertIsNone(out["strict"][1])
        self.assertEqual(out["radar"][1], 5.0)

    def test_outside_grid(self):
        c = radar.coarse_section(grid(-99), NOW)
        out = self.run_js(c, [["far", [35.0, 139.0], True]])
        self.assertEqual(out["far"], [None, None, 0])


class FrontendP1(unittest.TestCase):
    """P4 前端靜態回歸檢查：降雨預報改用下拉選單，不再有四排 chips 按鈕；
    P1-5 的誠實 id 要求不變（不再用寫死字串假裝 id 是回傳值）。"""

    def test_rain_dropdown_replaces_chips(self):
        src = open(APP, encoding="utf-8").read()
        self.assertIn("qsel", src)
        self.assertIn("optgroup", src)
        self.assertIn("qpfStep", src)
        self.assertIn("composites", src)
        self.assertIn("併圖版", src)
        self.assertNotIn('chips("qchips"', src)
        self.assertNotIn("qchipsComp", src)
        self.assertNotIn('sec.id || "F-D0047-009"', src)
        self.assertNotIn('sec.id || "F-D0047-011"', src)
        html = open(os.path.join(os.path.dirname(__file__), "..", "site", "index.html"), encoding="utf-8").read()
        self.assertIn('id="qsel"', html)
        self.assertIn('id="rain"', html)
        self.assertIn('data-tab="rain"', html)
        self.assertIn("想看什麼時候下雨，選那個時段", html)
        self.assertNotIn('id="qchips"', html)
        self.assertNotIn('id="qchipsComp"', html)


if __name__ == "__main__":
    unittest.main()
