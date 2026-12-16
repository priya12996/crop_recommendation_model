"""Smoke tests (stdlib unittest):  python -m unittest discover -s tests"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.pop("OPENWEATHER_API_KEY", None)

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
        self.assertEqual(data["weather"], "demo-fallback")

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

    def test_weather_demo_fallback_is_labelled(self):
        data = self.client.get("/api/weather?city=Bijnor").get_json()
        self.assertTrue(data["demo"])
        self.assertEqual(data["source"], "demo")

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
        res = self.client.get("/api/weather?city=Bijnor")
        self.assertEqual(res.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertIn("s-maxage=300", res.headers.get("Cache-Control", ""))
        res = self.client.post("/api/predict", json={"temperature": 20.9, "humidity": 82, "rainfall": 203})
        self.assertEqual(res.headers.get("Cache-Control"), "no-store")


if __name__ == "__main__":
    unittest.main()
