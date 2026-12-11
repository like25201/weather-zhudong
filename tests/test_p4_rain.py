"""P4 降雨預報獨立頁＋下拉選單＋箭頭／滑動：靜態檢查＋node 單元測試。

#475 教訓：workflow 先跑測試、後裝 Pillow／字型，所以這裡的測試只用字串檢查
與 node（不依賴 Pillow、不依賴字型），在 Actions 測試步驟一定跑得過。
"""
import json, os, shutil, subprocess, tempfile, unittest

APP = os.path.join(os.path.dirname(__file__), "..", "site", "app.js")
HTML = os.path.join(os.path.dirname(__file__), "..", "site", "index.html")
CSS = os.path.join(os.path.dirname(__file__), "..", "site", "app.css")

JS = r"""
const fs = require('fs');
const src = fs.readFileSync(process.argv[2], 'utf8');
const groupSrc = src.match(/const qpfGroup = [\s\S]*?\n\};/)[0];
const optsSrc = src.match(/function qpfOptions\([\s\S]*?\n\}/)[0];
const stepSrc = src.match(/function qpfStep\([\s\S]*?\n\}/)[0];
eval(groupSrc + ';globalThis.qpfGroup = qpfGroup');
eval(optsSrc + ';globalThis.qpfOptions = qpfOptions');
eval(stepSrc + ';globalThis.qpfStep = qpfStep');
function mkList(groups) {
  const list = [];
  for (const [g, labels] of groups) for (const l of labels) list.push({label: l, group: g});
  return list;
}
const full = mkList([["12h", ["0–12 小時", "12–24 小時", "24–36 小時", "36–48 小時"]],
  ["6h", ["0–6 小時", "6–12 小時", "12–18 小時", "18–24 小時", "24–30 小時", "30–36 小時", "36–42 小時", "42–48 小時"]],
  ["3h", ["0–3 小時", "3–6 小時", "6–9 小時", "9–12 小時"]]]);
const comps = [{label: "併圖版・逐 12 小時"}, {label: "併圖版・逐 6 小時（0–24）"},
  {label: "併圖版・逐 6 小時（24–48）"}, {label: "併圖版・逐 3 小時"}];
const labelFn = i => full[i].label;
const opts = qpfOptions(full, comps, labelFn);
const no3h = qpfOptions(mkList([["12h", ["0–12 小時", "12–24 小時", "24–36 小時", "36–48 小時"]],
  ["6h", ["0–6 小時", "6–12 小時", "12–18 小時", "18–24 小時", "24–30 小時", "30–36 小時", "36–42 小時", "42–48 小時"]]]), comps, labelFn);
const noComp = qpfOptions(full, [], labelFn);
const out = {
  n: opts.length,
  kinds: opts.map(o => o.kind + ":" + o.ref).join(","),
  labels: opts.map(o => o.label),
  groups: opts.filter(o => o.kind === "single").map(o => o.group),
  no3h_n: no3h.length,
  no3h_groups: [...new Set(no3h.filter(o => o.kind === "single").map(o => o.group))],
  noComp_first: noComp[0].kind + ":" + noComp[0].ref,
  step: [qpfStep(0, -1, 20), qpfStep(19, 1, 20), qpfStep(0, 1, 20), qpfStep(19, -1, 20),
    qpfStep(0, 1, 1), qpfStep(0, -1, 0), qpfStep(10, 1, 20), qpfStep(10, -1, 20)],
};
console.log(JSON.stringify(out));
"""


class P4Static(unittest.TestCase):
    def test_rain_tab_and_dropdown_html(self):
        html = open(HTML, encoding="utf-8").read()
        self.assertIn('<main id="rain" hidden>', html)
        self.assertIn('id="qsel"', html)
        self.assertIn('id="qprev"', html)
        self.assertIn('id="qnext"', html)
        self.assertIn('id="qboxwrap"', html)
        self.assertIn('data-tab="rain"', html)
        self.assertIn('<button data-tab="typhoon">颱風</button>', html)
        self.assertIn("想看什麼時候下雨，選那個時段", html)
        # 四排 chips 按鈕全部移除，降雨卡已搬出颱風頁
        self.assertNotIn('id="qchips"', html)
        self.assertNotIn('id="qchips6"', html)
        self.assertNotIn('id="qchips3"', html)
        self.assertNotIn('id="qchipsComp"', html)
        self.assertNotIn("颱風降雨", html)
        # 降雨卡在 rain main 裡，不在 typhoon main 裡
        self.assertLess(html.index('<main id="rain"'), html.index('id="qsel"'))
        self.assertLess(html.index('id="qsel"'), html.index('<main id="obs"'))

    def test_ncdr_wording_points_to_rain_tab(self):
        html = open(HTML, encoding="utf-8").read()
        self.assertIn("降雨預報頁", html)
        self.assertNotIn("颱風降雨頁", html)

    def test_app_js_wiring(self):
        src = open(APP, encoding="utf-8").read()
        self.assertIn("qpfOptions", src)
        self.assertIn("qpfStep", src)
        self.assertIn("optgroup", src)
        self.assertIn("touchstart", src)
        self.assertIn("touchend", src)
        self.assertIn("Math.abs(dx) >= 50", src)
        self.assertIn("ArrowLeft", src)
        self.assertIn("ArrowRight", src)
        self.assertIn('"rain"', src)          # 分頁切換包含 rain
        self.assertIn('if (tab === "rain") renderMaps();', src)
        self.assertIn("qsel", src)
        # 舊快取頁面沒有新元素時不報錯（guard）
        self.assertIn("if (!sel || !box || !cap) return;", src)
        # 滑動後的那次 click 不能觸發點圖放大
        self.assertIn("qpfSwallowUntil", src)
        css = open(CSS, encoding="utf-8").read()
        self.assertIn("#qsel", css)
        self.assertIn(".qpfnav", css)
        self.assertIn(".qpfarrow", css)


@unittest.skipUnless(shutil.which("node"), "沒有 node")
class P4JsTest(unittest.TestCase):
    def run_js(self):
        with tempfile.TemporaryDirectory() as d:
            js = os.path.join(d, "t.js")
            open(js, "w").write(JS)
            r = subprocess.run(["node", js, APP], capture_output=True, text=True, check=True)
        return json.loads(r.stdout)

    def test_flat_options_order_and_counts(self):
        out = self.run_js()
        # 併圖 4 ＋ 12h 4 ＋ 6h 8 ＋ 3h 4 ＝ 20，順序就是下拉選單與箭頭／滑動的順序
        self.assertEqual(out["n"], 20)
        self.assertEqual(out["kinds"],
                         "comp:0,comp:1,comp:2,comp:3,"
                         "single:0,single:1,single:2,single:3,"
                         "single:4,single:5,single:6,single:7,single:8,single:9,single:10,single:11,"
                         "single:12,single:13,single:14,single:15")
        self.assertEqual(out["groups"], ["12h"] * 4 + ["6h"] * 8 + ["3h"] * 4)
        self.assertEqual(out["labels"][0], "併圖版・逐 12 小時")
        self.assertEqual(out["labels"][4], "0–12 小時")

    def test_empty_group_produces_no_options(self):
        out = self.run_js()
        # 沒有 3h 圖：20 → 16，且沒有任何 3h 選項（optgroup 整組不出現）
        self.assertEqual(out["no3h_n"], 16)
        self.assertEqual(out["no3h_groups"], ["12h", "6h"])
        # 沒有併圖：第一個選項就是逐 12 小時第一張
        self.assertEqual(out["noComp_first"], "single:0")

    def test_step_stops_at_both_ends(self):
        out = self.run_js()
        self.assertEqual(out["step"], [None, None, 1, 18, None, None, 11, 9])


if __name__ == "__main__":
    unittest.main()
