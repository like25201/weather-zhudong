"""降雨預報頁融合版：靜態檢查＋node 單元測試（不依賴 Pillow／字型）。"""
import json, os, shutil, subprocess, tempfile, unittest

APP = os.path.join(os.path.dirname(__file__), "..", "site", "app.js")
HTML = os.path.join(os.path.dirname(__file__), "..", "site", "index.html")

JS = r"""
const fs = require('fs');
const src = fs.readFileSync(process.argv[2], 'utf8');
const grab = re => src.match(re)[0].replace(/^const (\w+)/, 'globalThis.$1');
for (const re of [/const parts = iso => \{[\s\S]*?\n\};/, /const qpfGroup = [\s\S]*?\n\};/, /const qpfBase = [\s\S]*?\n\};/])
  eval(grab(re));
for (const n of ['qpfSlots', 'qpfSlotInfo', 'qpfNextChange', 'qpfStep'])
  eval('globalThis.' + n + ' = ' + src.match(new RegExp('function ' + n + '\\([\\s\\S]*?\\n\\}'))[0]);
const t = s => Date.parse(s + ':00+08:00');
const list = [0,1,2,3].map(i => ({label: `${i*6}–${i*6+6} 小時`, group: '6h', issued: '2026-12-17T11:01:56+08:00', file: i + '.png'}));
const slots = qpfSlots(list, '6h', t('2026-12-17T13:00'));
const hourly = {
  '3小時降雨機率': [{t: '2026-12-17T12:00:00+08:00', end: '2026-12-17T15:00:00+08:00', ProbabilityOfPrecipitation: '30'},
    {t: '2026-12-17T18:00:00+08:00', end: '2026-12-17T21:00:00+08:00', ProbabilityOfPrecipitation: '20'}],
  '溫度': [{t: '2026-12-17T14:00:00+08:00', Temperature: '23'}, {t: '2026-12-17T19:00:00+08:00', Temperature: '19'},
    {t: '2026-12-17T20:00:00+08:00', Temperature: '5'}]};
const weekly = {'最低溫度': [{t: '2026-12-18T06:00:00+08:00', MinTemperature: '18'}, {t: '2026-12-20T06:00:00+08:00', MinTemperature: '10'}],
  '12小時降雨機率': [{t: '2026-12-21T06:00:00+08:00', ProbabilityOfPrecipitation: '90'}]};
console.log(JSON.stringify({
  starts: slots.map(s => (s.start - t('2026-12-17T14:00')) / 3600e3),
  later: qpfSlots(list, '6h', t('2026-12-17T20:00')).length,
  info: qpfSlotInfo(hourly, slots[0].start, slots[0].end),
  none: qpfSlotInfo(null, slots[0].start, slots[0].end),
  next: qpfNextChange(weekly, slots.at(-1).end),
  calm: qpfNextChange({}, slots.at(-1).end),
  step: [qpfStep(0, -1, 8), qpfStep(7, 1, 8), qpfStep(0, 1, 8)],
}));
"""


class RainPageStatic(unittest.TestCase):
    def test_html(self):
        html = open(HTML, encoding="utf-8").read()
        for i in ("qhead", "qslots", "qbox", "qsrc", "qweek", "qgroups"):
            self.assertIn(f'id="{i}"', html)
        self.assertNotIn('id="qsel"', html)
        self.assertNotIn("併圖版", html)

    def test_wiring(self):
        src = open(APP, encoding="utf-8").read()
        self.assertIn('if (tab === "rain") renderMaps();', src)
        self.assertIn('location.hash === "#rain"', src)
        self.assertIn("qpfSwallowUntil", src)


@unittest.skipUnless(shutil.which("node"), "沒有 node")
class RainPageJs(unittest.TestCase):
    def test_slots_and_summary(self):
        with tempfile.TemporaryDirectory() as d:
            js = os.path.join(d, "t.js")
            open(js, "w").write(JS)
            r = subprocess.run(["node", js, APP], capture_output=True, text=True, check=True)
        out = json.loads(r.stdout)
        self.assertEqual(out["starts"], [0, 6, 12, 18])
        self.assertEqual(out["later"], 3)          # 結束時刻到了的時段不列
        self.assertEqual(out["info"], {"pop": 30, "temp": "19–23°"})
        self.assertEqual(out["none"], {"pop": None, "temp": None})
        self.assertEqual(out["next"], "12/20 低溫 10°")
        self.assertIsNone(out["calm"])
        self.assertEqual(out["step"], [None, None, 1])


if __name__ == "__main__":
    unittest.main()
