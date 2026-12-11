import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import fetch


def st(**extra):
    return {"StationId": "A", "StationName": "測試", "ObsTime": {"DateTime": "2026-12-08T20:00:00+08:00"},
            "GeoInfo": {"CountyName": "新竹縣", "TownName": "竹東鎮", "Coordinates": [
                {"CoordinateName": "TWD67", "StationLatitude": "24.700", "StationLongitude": "121.000"},
                {"CoordinateName": "WGS84", "StationLatitude": "24.736", "StationLongitude": "121.090"}]}, **extra}


class T(unittest.TestCase):
    def test_special_values(self):
        self.assertIsNone(fetch.num("-99"))
        self.assertIsNone(fetch.num("X"))
        self.assertEqual(fetch.num("-3.5"), -3.5)
        self.assertEqual(fetch.rain("T"), "T")
        self.assertEqual(fetch.rain("-98"), 0.0)
        self.assertIsNone(fetch.rain("-99"))

    def test_wgs84_preferred(self):
        s = fetch.base_station(st())
        self.assertEqual((s["lat"], s["lon"], s["km"]), (24.736, 121.09, 0.0))

    def test_rain_case_insensitive(self):
        rec = {"Station": [st(RainfallElement={"Past6Hr": {"Precipitation": "1.5"}, "Past1hr": {"Precipitation": "0.5"}})]}
        s = fetch.rain_stations(rec)[0]
        self.assertEqual((s["h6"], s["h1"], s["h24"]), (1.5, 0.5, None))

    def test_partial_failure(self):
        def f(ds, p):
            if ds == "O-A0002-001":
                raise RuntimeError("HTTP 500")
            if ds.startswith("O-"):
                return {"Station": [st(WeatherElement={"AirTemperature": "20.1"})]}
            return {"Locations": []}
        out = fetch.build(f)
        self.assertTrue(out["obs.json"]["weather"]["ok"])
        self.assertFalse(out["obs.json"]["rain"]["ok"])
        self.assertFalse(out["forecast.json"]["hourly"]["ok"])

    def test_section_writes_id(self):
        # P1-5：section() 有給 dataset 就寫入 id，失敗時也寫（前端顯示的是回傳值本身）。
        ok = fetch.section(lambda: {"x": 1}, "F-D0047-009")
        self.assertEqual(ok["id"], "F-D0047-009")
        self.assertTrue(ok["ok"])
        bad = fetch.section(lambda: (_ for _ in ()).throw(ValueError("空")), "F-D0047-011")
        self.assertEqual(bad["id"], "F-D0047-011")
        self.assertFalse(bad["ok"])
        self.assertNotIn("id", fetch.section(lambda: {"x": 1}))

    def test_build_forecast_ids(self):
        # P1-5：forecast.json 的 hourly/weekly 一定有 id，不再靠前端 fallback 假裝。
        def f(ds, p):
            if ds.startswith("O-"):
                return {"Station": [st(WeatherElement={"AirTemperature": "20.1"})]}
            return {"Locations": []}
        out = fetch.build(f)
        self.assertEqual(out["forecast.json"]["hourly"]["id"], "F-D0047-009")
        self.assertEqual(out["forecast.json"]["weekly"]["id"], "F-D0047-011")

    def test_typhoon(self):
        fx = {"DateTime": "2026-12-08T14:00:00+08:00", "CoordinateLatitude": "18.0", "CoordinateLongitude": "130.0",
              "Circle15ms": {"Radius": "150"}}
        fc = {"InitialTime": "2026-12-08T14:00:00+08:00", "ForecastHour": "24", "CoordinateLatitude": "20",
              "CoordinateLongitude": "126", "Radius70PercentProbability": "120"}
        out = fetch.typhoons({"TropicalCyclones": {"TropicalCyclone": [
            {"TyphoonName": "TEST", "AnalysisData": {"Fix": [fx]}, "ForecastData": {"Fix": [fc]}}]}})["list"][0]
        self.assertEqual((out["past"][0]["r15"], out["future"][0]["r70"], out["future"][0]["time"][:10]), (150, 120, "2026-12-09"))
        self.assertEqual(fetch.typhoons({"TropicalCyclones": {}}), {"list": []})
        with self.assertRaises(ValueError):
            fetch.typhoons({"unexpected": 1})


if __name__ == "__main__":
    unittest.main()
