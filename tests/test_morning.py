import json, os, sys, tempfile, unittest
from datetime import datetime
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import fetch, morning
try:
    import PIL  # noqa
    HAS_PIL = True
except Exception:  # 半安裝的 Pillow 也算沒有，跳過而非硬失敗
    HAS_PIL = False


def has_fonts(*weights):
    # 畫圖測試要同時有 Pillow 與實際用到的每個字重；缺任一就跳過。
    # 2026-12-11 19:50 事件：apt 裝字型逾時、Pillow 已裝好，
    # 只檢查 Pillow 的測試硬失敗，整輪更新被擋下。
    return HAS_PIL and all(
        os.path.exists(f"/usr/share/fonts/opentype/noto/NotoSansCJK-{w}.ttc")
        for w in weights)

at = lambda h, m=0, d=10: datetime(2026, 12, d, h, m, tzinfo=fetch.TPE)
ENV = {"LINE_TOKEN": "t", "LINE_USER_ID": "u", "SITE_URL": "https://x.invalid/"}


def records(day="2026-12-10"):
    def el(name, key, vals, k="DataTime"):
        return {"ElementName": name, "Time": [{k: f"{day}T{h:02d}:00:00+08:00", "ElementValue": [{key: v}]} for h, v in vals]}
    locs = [{"LocationName": c, "WeatherElement": [
        el("溫度", "Temperature", [(6, "20"), (12, "26")]),
        el("3小時降雨機率", "ProbabilityOfPrecipitation", [(6, "30"), (12, "70"), (18, "-")], "StartTime"),
        el("天氣現象", "Weather", [(6, "陰")], "StartTime")]} for _, cs in morning.REGIONS for c in cs]
    return {"Locations": [{"Location": locs}]}


class Morning(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.out, self.st = os.path.join(t.name, "data"), os.path.join(t.name, "m")
        os.makedirs(self.out)

    def maps(self, issued):
        morning.dump(os.path.join(self.out, "typhoon.json"), {"maps": {"data": [{"label": "0–12 小時", "file": "qpf/0.png", "issued": issued}]}})

    def build(self, now, mode="auto", recs=None):
        return morning.build(self.out, self.st, now, mode, "k", get_records=lambda: recs or records(f"{now:%Y-%m-%d}"),
                             chart=lambda *a: None, draw=lambda p, *a: open(p, "wb").write(b"x"))

    def send(self, now, mode="auto", ok=True):
        return morning.push(self.st, now, mode, ENV, sender=lambda *a: ok)

    def test_rain_map_picks_12h_not_6h(self):
        # 6h 圖加入後，早報雨量圖仍要精確取 "0–12 小時"，不能誤取 "0–6 小時"。
        morning.dump(os.path.join(self.out, "typhoon.json"), {"maps": {"data": [
            {"label": "0–6 小時", "file": "qpf/4.png", "issued": "2026-12-10T05:00:00+08:00"},
            {"label": "0–12 小時", "file": "qpf/0.png", "issued": "2026-12-10T04:55:00+08:00"},
        ]}})
        path, issued, fresh = morning.rain_map(self.out, at(5, 40))
        self.assertTrue(path.endswith("qpf/0.png"))
        self.assertEqual(issued.hour, 4)

    def test_aggregate_missing_is_none(self):
        r = morning.regions({"臺北市": morning.county_summary(morning.counties(records())["臺北市"], "2026-12-10")})
        self.assertEqual(r[0]["pops"], [30, 70, None])
        self.assertIsNone(r[1]["hi"])

    def test_outside_window_nothing(self):
        for h, m in ((5, 30), (8, 0), (23, 0)):
            self.assertFalse(self.build(at(h, m)))

    def test_wait_then_fallback(self):
        self.maps("2026-12-09T23:00:00+08:00")
        self.assertFalse(self.build(at(5, 40)))
        self.assertTrue(self.build(at(6, 10)))

    def test_send_once_and_retry(self):
        self.maps("2026-12-10T04:55:00+08:00")
        self.assertTrue(self.build(at(5, 40)))
        self.assertFalse(self.send(at(5, 42), ok=False))
        self.assertFalse(self.build(at(5, 50)))
        self.assertTrue(self.send(at(5, 52)))
        self.assertFalse(self.send(at(6, 0)))
        self.assertTrue(morning.publish(self.out, self.st, at(12)).startswith("morning-20261210-0540"))
        self.assertIsNone(morning.publish(self.out, self.st, at(1, d=11)))

    def test_preview_never_sends_and_is_redone(self):
        self.assertTrue(self.build(at(1), "preview"))
        self.assertFalse(self.send(at(1), "preview"))
        self.assertFalse(self.send(at(5, 50)))
        self.assertTrue(self.build(at(6, 20)))

    def test_early_manual_send_does_not_block_schedule(self):
        self.maps("2026-12-10T04:55:00+08:00")
        self.build(at(1), "send")
        self.assertTrue(self.send(at(1), "send"))
        self.assertTrue(self.build(at(5, 40)))
        self.assertTrue(self.send(at(5, 41)))

    def test_preview_in_window_does_not_skip_wait(self):
        self.build(at(5, 45), "preview")
        self.assertFalse(self.send(at(5, 50)))
        self.assertFalse(self.build(at(5, 50)))     # 雨量圖未更新，繼續等
        self.assertTrue(self.build(at(6, 10)))

    def test_real_render(self):
        if not has_fonts("Regular", "Bold"):   # render() 兩種字重都用
            self.skipTest("沒有 Pillow 或 Noto CJK 字型（Regular/Bold）")
        p = os.path.join(self.out, "a.jpg")
        morning.render(p, at(6), morning.regions({}), "x")
        self.assertGreater(os.path.getsize(p), 10000)

    def test_incomplete_data_raises(self):
        with self.assertRaises(ValueError):
            self.build(at(9), "preview", recs={"Locations": []})

    # ---- P1-2：雨勢五級圖例與摘要 ----
    def test_rain_level_thresholds(self):
        # 閾值寫明在程式內：微 0.5–5、少 5–15、中 15–30、多 30–50、強 >50（12h 累積 mm）。
        self.assertIsNone(morning.rain_level(None))
        self.assertIsNone(morning.rain_level(0.4))
        self.assertEqual(morning.rain_level(0.5), "微")
        self.assertEqual(morning.rain_level(4.9), "微")
        self.assertEqual(morning.rain_level(5), "少")
        self.assertEqual(morning.rain_level(15), "中")
        self.assertEqual(morning.rain_level(30), "多")
        self.assertEqual(morning.rain_level(50), "強")
        self.assertEqual(morning.rain_level(300), "強")
        self.assertEqual([r[0] for r in morning.RAIN_LEVELS], ["微", "少", "中", "多", "強"])

    @unittest.skipUnless(HAS_PIL, "沒有 Pillow")
    def test_rain_max_from_image(self):
        from PIL import Image
        # 在 RAIN_CROP 範圍左上（北部）塗一塊 #FA0300（SCALE 第 9 格，下限 50mm）。
        p = os.path.join(self.out, "rain.png")
        im = Image.new("RGB", (400, 500), "#FFFFFF")
        from PIL import ImageDraw
        ImageDraw.Draw(im).rectangle([130, 70, 200, 200], fill="#FA0300")
        im.save(p, "PNG")
        est = morning.rain_max_from_image(p)
        self.assertEqual(est["mm"], 50)
        self.assertEqual(est["level"], "強")
        self.assertEqual(est["region"], "北部")
        self.assertEqual(morning.rain_summary_text(est), "今日累積雨量最大約 50mm（主要降雨區：北部）・雨勢：強")
        # 全白圖：沒有雨色 → None；不存在的檔 → None（不報錯）。
        q = os.path.join(self.out, "blank.png")
        Image.new("RGB", (400, 500), "#FFFFFF").save(q, "PNG")
        self.assertIsNone(morning.rain_max_from_image(q))
        self.assertIsNone(morning.rain_max_from_image(os.path.join(self.out, "nope.png")))
        self.assertIsNone(morning.rain_summary_text(None))

    # ---- P1-3：概況關鍵詞標註（半自動，含關鍵詞才畫） ----
    def test_surface_annotations_keyword_only(self):
        self.assertEqual(morning.surface_annotations("新竹縣：東北季風增強，短暫雨。"), ["東北季風"])
        self.assertEqual(morning.surface_annotations("鋒面南下，東北季風增強。"), ["東北季風", "鋒面"])
        self.assertEqual(morning.surface_annotations("晴時多雲。"), [])
        self.assertEqual(morning.surface_annotations(None), [])
        self.assertEqual(morning.surface_annotations(""), [])

    @unittest.skipUnless(has_fonts("Bold"), "沒有 Pillow 或 Noto CJK Bold 字型")
    def test_annotate_surface_counts(self):
        from PIL import Image, ImageDraw
        img = Image.new("RGB", (680, 640), "#FFFFFF")
        d = ImageDraw.Draw(img)
        self.assertEqual(morning.annotate_surface(d, "東北季風增強。"), 1)
        self.assertEqual(morning.annotate_surface(d, "鋒面南下，東北季風增強。"), 2)
        self.assertEqual(morning.annotate_surface(d, "晴時多雲。"), 0)

    def test_surface_note_rule_based(self):
        self.assertIsNone(morning.surface_note("晴時多雲。"))
        n = morning.surface_note("大陸冷高壓南下，東北季風增強。")
        self.assertIn("規則判讀，非人工", n)
        for k in ("東北季風", "冷高壓"):
            self.assertIn(k, n)
        self.assertNotIn("位於", n)          # 不編造位置
        if has_fonts("Regular", "Bold"):
            n = morning.surface_note("東北季風、鋒面、冷氣團、冷高壓")
            self.assertLessEqual(morning.font(18, "Bold").getlength(n), morning.SW - 20)   # 最長情況也放得進地面圖寬

    # ---- P1-4：早報圖尺寸、頁腳與 LINE 預覽 ----
    def test_real_render_p1_size_and_summary(self):
        if not has_fonts("Regular", "Bold"):   # render() 兩種字重都用
            self.skipTest("沒有 Pillow 或 Noto CJK 字型（Regular/Bold）")
        from PIL import Image
        p = os.path.join(self.out, "b.jpg")
        morning.render(p, at(6), morning.regions({}), "產圖 12/10 05:40",
                       headline="明天明顯轉涼，竹東高溫降約 7°。",
                       rain_summary="今日最大雨量約 40mm（北部）・雨勢：多")
        with Image.open(p) as im:
            self.assertEqual(im.size, (1080, 1360 + morning.UP + morning.HEAD_GAP))   # P1-4 圖高加高，容納 24pt 頁腳
        self.assertGreater(os.path.getsize(p), 10000)

    @unittest.skipUnless(HAS_PIL, "沒有 Pillow")
    def test_publish_preview_720x960(self):
        from PIL import Image
        self.maps("2026-12-10T04:55:00+08:00")

        def real_draw(path, *a, **k):
            Image.new("RGB", (1080, 1360 + morning.UP), "#FFFFFF").save(path, "JPEG")

        self.assertTrue(morning.build(self.out, self.st, at(5, 40), "auto", "k",
                                      get_records=lambda: records("2026-12-10"),
                                      chart=lambda *a: None, draw=real_draw))
        name = morning.publish(self.out, self.st, at(12))
        self.assertTrue(name.startswith("morning-20261210-0540"))
        prev = os.path.join(self.out, name.replace(".jpg", "-preview.jpg"))
        self.assertTrue(os.path.exists(prev))
        with Image.open(prev) as im:
            self.assertEqual(im.size, (720, 960))
        meta = morning.load(os.path.join(self.out, "morning.json"))
        self.assertEqual(meta["preview"], name.replace(".jpg", "-preview.jpg"))

    def test_make_preview_missing_file_is_false(self):
        self.assertFalse(morning.make_preview(os.path.join(self.out, "nope.jpg"),
                                              os.path.join(self.out, "p.jpg")))


if __name__ == "__main__":
    unittest.main()
