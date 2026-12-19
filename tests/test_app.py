"""Smoke tests (stdlib unittest):  python -m unittest discover -s tests"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.pop("OPENWEATHER_API_KEY", None)

import app as app_module  # noqa: E402
from app import app  # noqa: E402


class CropAppTest(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_home(self):
        res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Crop Recommendation", res.data)

    def test_health(self):
        data = self.client.get("/api/health").get_json()
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["rows"], 2200)
        self.assertEqual(data["n_classes"], 22)
        self.assertIn("live-no-key", data["weather"])

    def test_predict_rice_like(self):
        res = self.client.post(
            "/api/predict",
            json={"temperature": 20.9, "humidity": 82, "rainfall": 203},
        )
        self.assertEqual(res.status_code, 200)
        preds = res.get_json()["predictions"]
        self.assertEqual(len(preds), 3)
        self.assertEqual(preds[0]["crop"], "rice")
        self.assertGreater(preds[0]["confidence"], 0.5)
        self.assertIn("fertilizer", preds[0]["info"])

    def test_predict_validation(self):
        for payload in (
            {},
            {"temperature": "hot", "humidity": 50, "rainfall": 100},
            {"temperature": 25, "humidity": 150, "rainfall": 100},
            {"temperature": 25, "humidity": 50, "rainfall": -5},
        ):
            res = self.client.post("/api/predict", json=payload)
            self.assertEqual(res.status_code, 400, payload)
            self.assertIn("error", res.get_json())

    def _mock_open_meteo(self):
        calls = {"n": 0}
        def fake_get_json(url, params=None, timeout=6):
            calls["n"] += 1
            if "geocoding" in url:
                return {"results": [{"name": "Bijnor", "country": "India",
                                      "country_code": "IN", "admin1": "Uttar Pradesh",
                                      "latitude": 29.373, "longitude": 78.136}]}
            return {"current": {"temperature_2m": 21.5, "relative_humidity_2m": 70,
                                 "weather_code": 2, "precipitation": 0.0},
                    "daily": {"precipitation_sum": [10.0, 5.5, 0, 0, 2.0, 0, 0]}}
        app_module._http_get_json = fake_get_json
        app_module._weather_cache.clear()
        app_module._geocode_cache.clear()
        return calls

    def test_weather_live_open_meteo_and_cached(self):
        calls = self._mock_open_meteo()
        data = self.client.get("/api/weather?city=Bijnor").get_json()
        self.assertFalse(data["demo"])
        self.assertEqual(data["source"], "Open-Meteo")
        self.assertEqual(data["temperature"], 21.5)
        # Rainfall filled = next-7-days forecast total.
        self.assertEqual(data["rainfall"], 17.5)
        self.client.get("/api/weather?city=Bijnor")
        self.assertEqual(calls["n"], 2)  # cached, no new HTTP

    def test_weather_demo_only_when_providers_down(self):
        original = app_module._fetch_weather_city
        app_module._fetch_weather_city = lambda city: None
        try:
            data = self.client.get("/api/weather?city=Bijnor").get_json()
        finally:
            app_module._fetch_weather_city = original
        self.assertTrue(data["demo"])
        self.assertEqual(data["source"], "demo")

    def test_predict_extrapolation_warning(self):
        res = self.client.post("/api/predict",
                               json={"temperature": 55, "humidity": 82, "rainfall": 203})
        self.assertEqual(res.status_code, 200)
        self.assertTrue(any("temperature" in w for w in res.get_json()["warnings"]))
        res = self.client.post("/api/predict",
                               json={"temperature": 20.9, "humidity": 82, "rainfall": 203})
        self.assertEqual(res.get_json()["warnings"], [])

    def test_weather_requires_city(self):
        res = self.client.get("/api/weather")
        self.assertEqual(res.status_code, 400)
        body = res.get_json()
        self.assertIn("error", body)
        self.assertIn("detail", body)

    def test_error_shape_and_ranges(self):
        for payload in (
            {"temperature": 999, "humidity": 50, "rainfall": 100},
            {"temperature": True, "humidity": 50, "rainfall": 100},
            {"temperature": 25, "humidity": 50, "rainfall": "nan"},
            {"temperature": 25, "humidity": 50},
        ):
            res = self.client.post("/api/predict", json=payload)
            self.assertEqual(res.status_code, 400, payload)
            self.assertEqual(set(res.get_json()), {"error", "detail"})

    def test_method_not_allowed_json(self):
        res = self.client.get("/api/predict")
        self.assertEqual(res.status_code, 405)
        self.assertIn("detail", res.get_json())
        self.assertIn("POST", res.headers.get("Allow", ""))

    def test_city_sanitization(self):
        for city in ("<script>", "x" * 81, "Bijnor;DROP"):
            res = self.client.get("/api/weather", query_string={"city": city})
            self.assertEqual(res.status_code, 400, city)

    def test_security_and_cache_headers(self):
        self._mock_open_meteo()
        res = self.client.get("/api/weather?city=Bijnor")
        self.assertEqual(res.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertIn("s-maxage=300", res.headers.get("Cache-Control", ""))
        res = self.client.post("/api/predict", json={"temperature": 20.9, "humidity": 82, "rainfall": 203})
        self.assertEqual(res.headers.get("Cache-Control"), "no-store")


if __name__ == "__main__":
    unittest.main()


class CropFitTest(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_predict_includes_dataset_fit(self):
        res = self.client.post(
            "/api/predict",
            json={"temperature": 20.9, "humidity": 82, "rainfall": 203},
        )
        self.assertEqual(res.status_code, 200)
        top = res.get_json()["predictions"][0]
        self.assertEqual(top["crop"], "rice")
        fit = top["fit"]
        self.assertEqual(set(fit), {"temperature", "humidity", "rainfall"})
        for feature, f in fit.items():
            self.assertLessEqual(f["typical_low"], f["median"])
            self.assertLessEqual(f["median"], f["typical_high"])
            self.assertIn(f["status"], ("within", "below", "above"))
        # Rice-like inputs sit inside rice's typical rainfall band.
        self.assertEqual(fit["rainfall"]["status"], "within")
        self.assertEqual(fit["rainfall"]["value"], 203)

    def test_fit_flags_out_of_range_condition(self):
        res = self.client.post(
            "/api/predict",
            json={"temperature": 20.9, "humidity": 82, "rainfall": 20},
        )
        preds = res.get_json()["predictions"]
        # Whatever wins, its rainfall fit must honestly flag 20mm if the
        # crop's typical band starts above it.
        for p in preds:
            f = p["fit"]["rainfall"]
            if f["typical_low"] > 20:
                self.assertEqual(f["status"], "below")
