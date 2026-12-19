"""Crop Recommendation — single merged Flask app (repo root).

Merges the two previously unconnected apps that lived under ``Desktop/``:
  * the RandomForest ML app (``Desktop/crop_recommendation/``), and
  * the agriculture dashboard lookup app (``Desktop/py/app.py``).

Fixes vs. the originals:
  * 7-argument call vs. 3-argument ``predict_crop`` TypeError — the form/API
    now asks only for the 3 features the model was trained on
    (temperature, humidity, rainfall). No N/P/K/pH fields are collected,
    because the model never saw them.
  * Hardcoded Windows model path — gone. There is no pickle at runtime:
    the model is trained once (lazy singleton) from the bundled
    ``data/crops.csv`` (2,200 rows; training takes well under a second),
    so there is no 22 MiB binary to ship and no pickle/sklearn-version
    fragility. See README "Model card" for the decision and metrics.
  * Pickle reloaded on every request — replaced by the lazy singleton.
  * Missing templates (both apps crashed on ``/``) — ``templates/`` and
    ``static/`` now exist.
  * Hardcoded OpenWeatherMap / Plant.id API keys — removed. Weather is
    live WITHOUT any key (Open-Meteo primary, MET Norway fallback; an
    optional ``OPENWEATHER_API_KEY`` env var is only a third fallback),
    with a clearly labelled demo sample only if every provider is
    unreachable. Plant.id disease detection is not carried over (it
    needs a paid key; see README).
"""

import csv
import json
import math
import os
import re
import threading
import time
from collections import defaultdict, deque
import urllib.error
import urllib.parse
import urllib.request

from flask import Flask, jsonify, render_template, request

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_PATH = os.path.join(BASE_DIR, "data", "crops.csv")

app = Flask(__name__)

app.config["MAX_CONTENT_LENGTH"] = 16 * 1024  # predict payloads are tiny

# --- Hardening helpers -----------------------------------------------------
# Consistent error shape for every API failure: {"error": ..., "detail": ...}
# ("error" stays a short human-readable string for older clients; the
# frontend prefers "detail" when present).
def api_error(message, detail=None, status=400):
    return jsonify(error=message, detail=detail or message), status


# Per-instance in-memory rate limit. HONEST LIMIT: on serverless each warm
# instance has its own counter and cold starts reset it, so this only
# blunts bursts/abuse from one client hitting one instance -- it is NOT a
# global quota. For a hard limit use Vercel Firewall / Upstash Redis.
_RATE_LIMITS = {"predict": (60, 60), "weather": (60, 60)}  # (max, window s)
_rate_hits = defaultdict(deque)
_rate_lock = threading.Lock()


def rate_limited(bucket):
    limit, window = _RATE_LIMITS[bucket]
    client = (request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
              or request.remote_addr or "unknown")
    now = time.monotonic()
    with _rate_lock:
        hits = _rate_hits[(bucket, client)]
        while hits and hits[0] <= now - window:
            hits.popleft()
        if len(hits) >= limit:
            retry = max(1, int(window - (now - hits[0])) + 1)
            resp, status = api_error(
                "Too many requests",
                f"Rate limit: {limit} {bucket} requests per {window}s per client. Retry in {retry}s.",
                429)
            resp.headers["Retry-After"] = str(retry)
            return resp, status
        hits.append(now)
    return None


_CITY_RE = re.compile(r"^[A-Za-z\u00C0-\u024F\u0900-\u097F][A-Za-z\u00C0-\u024F\u0900-\u097F .,'-]*$")


def clean_city(raw):
    """Return (city, error_detail). Length-capped, no markup/control chars."""
    city = " ".join((raw or "").split())
    if not city:
        return None, "'city' query parameter is required, e.g. /api/weather?city=Bijnor"
    if len(city) > 80:
        return None, "'city' must be at most 80 characters."
    if not _CITY_RE.match(city):
        return None, "'city' may contain only letters, spaces, hyphens, apostrophes, dots and commas."
    return city, None


@app.after_request
def _security_headers(resp):
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    resp.headers.setdefault("Permissions-Policy", "geolocation=(), camera=(), microphone=()")
    if request.path.startswith("/api/") and "Cache-Control" not in resp.headers:
        resp.headers["Cache-Control"] = "no-store"
    return resp


FEATURES = ("temperature", "humidity", "rainfall")

# Plausible agronomic input ranges (dataset ranges are narrower; see README).
RANGES = {
    "temperature": (-10.0, 60.0, "°C"),
    "humidity": (0.0, 100.0, "%"),
    "rainfall": (0.0, 1000.0, "mm"),
}

# ---------------------------------------------------------------------------
# Crop guidance cards.
# Fertilizer / soil / season / rotation entries are reused (and extended to
# all 22 model classes) from the lookup tables in Desktop/py/app.py.
# Pest guidance is general IPM advice rather than specific chemical
# recommendations: always follow the product label and local regulations.
# ---------------------------------------------------------------------------
_CROP_INFO = {
    "rice":        {"fertilizer": "Ammonium sulfate, zinc sulfate; split nitrogen doses", "soil": "Clay / clay loam, puddled", "season": "Kharif (sow Jun–Jul, harvest Oct–Nov)", "rotation_next": "Maize or a pulse (lentil/chickpea)", "pest": "Scout for stem borer and blast; keep field sanitation, use resistant varieties, neem-based sprays first."},
    "maize":       {"fertilizer": "NPK (12:32:16) basal + urea top-dressing", "soil": "Sandy loam to loam, well drained", "season": "Kharif (sow Jun–Jul) or Rabi in mild areas", "rotation_next": "Barley, chickpea or soybean", "pest": "Watch for fall armyworm; pheromone traps, early scouting and neem/approved bio-pesticides first."},
    "chickpea":    {"fertilizer": "Phosphatic fertilizer (DAP/SSP) + Rhizobium seed treatment; little nitrogen", "soil": "Loam to clay loam, well drained", "season": "Rabi (sow Oct–Nov, harvest Mar–Apr)", "rotation_next": "Maize, sorghum or cotton", "pest": "Pod borer is the main pest; pheromone traps, bird perches and NPV/neem before chemicals."},
    "kidneybeans": {"fertilizer": "NPK basal with emphasis on phosphorus and potash", "soil": "Loam, well drained, pH 6–7.5", "season": "Kharif in hills / Rabi in plains", "rotation_next": "Maize or wheat", "pest": "Watch for anthracnose and aphids; clean seed, spacing for airflow, neem spray for aphids."},
    "pigeonpeas":  {"fertilizer": "Phosphatic fertilizer + Rhizobium; gypsum if sulphur-deficient", "soil": "Loam to clay loam, deep and well drained", "season": "Kharif (sow Jun–Jul, long duration)", "rotation_next": "Wheat or maize (intercrop with sorghum/soybean works well)", "pest": "Pod borer complex; pheromone traps and timely harvest, avoid broad-spectrum sprays during flowering."},
    "mothbeans":   {"fertilizer": "Light phosphatic dose; compost helps in sandy soils", "soil": "Sandy / sandy loam, drought-prone areas", "season": "Kharif (sow Jul, short duration)", "rotation_next": "Pearl millet or cluster bean", "pest": "Generally hardy; watch for yellow mosaic virus — remove infected plants, control whitefly."},
    "mungbean":    {"fertilizer": "Phosphatic fertilizer + Rhizobium; foliar urea at flowering if needed", "soil": "Sandy loam to loam", "season": "Kharif / summer (60–70 days)", "rotation_next": "Wheat or mustard", "pest": "Whitefly spreads yellow mosaic; yellow sticky traps and neem oil."},
    "blackgram":   {"fertilizer": "Phosphatic fertilizer + Rhizobium seed treatment", "soil": "Loam to clay loam, moisture-retentive", "season": "Kharif / summer", "rotation_next": "Wheat or maize", "pest": "Watch for leaf crinkle and pod borer; clean seed and field sanitation."},
    "lentil":      {"fertilizer": "Phosphatic fertilizer; sulphur if deficient", "soil": "Loam, well drained", "season": "Rabi (sow Oct–Nov, harvest Mar)", "rotation_next": "Maize or rice (rice–lentil relay is common)", "pest": "Wilt and rust are key diseases; resistant varieties and seed treatment."},
    "pomegranate": {"fertilizer": "FYM/compost + NPK in split doses around the canopy", "soil": "Loam to sandy loam, well drained", "season": "Perennial; bahar treatment decides flowering", "rotation_next": "Perennial orchard — intercrop pulses/vegetables when young", "pest": "Fruit borer and bacterial blight; bag fruits, prune for airflow, orchard sanitation."},
    "banana":      {"fertilizer": "Heavy feeder: FYM + NPK in frequent split doses, potash especially", "soil": "Rich loam, high organic matter", "season": "Year-round planting (avoid peak summer/winter)", "rotation_next": "Follow with a legume or vegetable after ratoon cycles", "pest": "Watch for Panama wilt and sigatoka; tissue-culture plants and clean planting material."},
    "mango":       {"fertilizer": "FYM + NPK per tree age, applied after harvest and before flowering", "soil": "Deep loam, well drained", "season": "Perennial; flowering Dec–Feb, harvest Apr–Jul", "rotation_next": "Perennial orchard — intercrop when young", "pest": "Hopper and fruit fly; traps, orchard sanitation and timely harvest."},
    "grapes":      {"fertilizer": "FYM + NPK via fertigation in split doses", "soil": "Sandy loam to loam, excellent drainage", "season": "Perennial; pruning cycles decide harvest", "rotation_next": "Perennial vineyard", "pest": "Downy/powdery mildew; canopy management and preventive fungicide schedule per local advisory."},
    "watermelon":  {"fertilizer": "FYM + NPK basal, nitrogen/potash through drip", "soil": "Sandy loam, warm soil", "season": "Summer (sow Jan–Mar) / Kharif in some areas", "rotation_next": "A cereal or pulse; avoid cucurbits back-to-back", "pest": "Fruit fly and downy mildew; traps, mulching and field sanitation."},
    "muskmelon":   {"fertilizer": "FYM + NPK, potash for sweetness", "soil": "Sandy loam, well drained", "season": "Summer (sow Jan–Mar)", "rotation_next": "Maize or a pulse; avoid cucurbits back-to-back", "pest": "Red pumpkin beetle at seedling stage; protect young plants, neem-based control."},
    "apple":       {"fertilizer": "FYM + NPK per tree age in split doses", "soil": "Loam, needs winter chilling hours", "season": "Perennial (temperate hills); harvest Aug–Oct", "rotation_next": "Perennial orchard", "pest": "Scab and codling moth; orchard sanitation, traps and local spray schedule."},
    "orange":      {"fertilizer": "FYM + NPK split doses, zinc/micronutrients if deficient", "soil": "Loam to sandy loam, well drained", "season": "Perennial; main harvest Nov–Feb", "rotation_next": "Perennial orchard — intercrop pulses when young", "pest": "Citrus psylla (greening vector) and canker; clean nursery plants, prune infected twigs."},
    "papaya":      {"fertilizer": "FYM + NPK in frequent small doses", "soil": "Loam, very well drained (waterlogging kills)", "season": "Year-round (avoid frost)", "rotation_next": "A legume or vegetable; do not replant papaya immediately", "pest": "Papaya ringspot virus via aphids; rogue infected plants, barrier crops, netting in nursery."},
    "coconut":     {"fertilizer": "NPK + magnesium, basin application with mulch", "soil": "Sandy loam to laterite, coastal/alluvial", "season": "Perennial; harvest year-round", "rotation_next": "Perennial — intercrop banana/pineapple/cocoa", "pest": "Rhinoceros beetle and red palm weevil; crown cleaning and pheromone traps."},
    "cotton":      {"fertilizer": "NPK (20:20:0) basal + nitrogen splits; sulphur/zinc if deficient", "soil": "Black cotton soil / loam, well drained", "season": "Kharif (sow Apr–Jun, picks Oct–Jan)", "rotation_next": "Tomato, soybean or a pulse", "pest": "Pink bollworm and whitefly; Bt hybrids, pheromone traps, avoid early broad-spectrum sprays."},
    "jute":        {"fertilizer": "Nitrogen in splits + phosphatic/potash basal; compost helps fibre quality", "soil": "Alluvial loam, high rainfall areas", "season": "Pre-Kharif/Kharif (sow Mar–May)", "rotation_next": "Rice or a pulse after jute", "pest": "Stem weevil and semilooper; early sowing and field sanitation."},
    "coffee":      {"fertilizer": "Compost + NPK split doses under shade", "soil": "Lateritic loam, acidic, shaded", "season": "Perennial (hill areas); harvest Nov–Feb", "rotation_next": "Perennial plantation — shade trees and intercrops", "pest": "Coffee berry borer and leaf rust; sanitation, timely picking, resistant varieties."},
}

# ---------------------------------------------------------------------------
# Model: trained once from the bundled CSV (lazy singleton, thread-safe).
# 60 trees / depth 10 / min_samples_leaf=2 — see README model card:
# hold-out accuracy matches/beats the original 200-tree unlimited model
# while training in ~0.2 s, so no binary model file is needed at all.
# ---------------------------------------------------------------------------
_model = None
_model_lock = threading.Lock()
_model_meta = {}


def _load_dataset():
    xs, ys = [], []
    with open(DATA_PATH, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            xs.append([float(row[f]) for f in FEATURES])
            ys.append(row["label"].strip().lower())
    return xs, ys


def _percentile(sorted_values, q):
    """Linear-interpolation percentile (q in 0..1) of a sorted list."""
    if not sorted_values:
        return None
    pos = q * (len(sorted_values) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(sorted_values) - 1)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo)


def _crop_stats(xs, ys):
    """Per-crop typical ranges from the training data itself.

    For each crop/feature: median and the 10th-90th percentile band of the
    rows labelled with that crop. This is what powers the honest
    "why this crop / how do my conditions compare" explanation -- it is
    descriptive statistics of data/crops.csv, not agronomy advice.
    """
    by_crop = defaultdict(list)
    for row, label in zip(xs, ys):
        by_crop[label].append(row)
    stats = {}
    for crop, rows in by_crop.items():
        stats[crop] = {}
        for i, feature in enumerate(FEATURES):
            values = sorted(row[i] for row in rows)
            stats[crop][feature] = {
                "median": round(_percentile(values, 0.5), 1),
                "typical_low": round(_percentile(values, 0.10), 1),
                "typical_high": round(_percentile(values, 0.90), 1),
                "samples": len(values),
            }
    return stats


def get_model():
    """Return the trained model, training it on first use (once per process)."""
    global _model
    if _model is None:
        with _model_lock:
            if _model is None:
                from sklearn.ensemble import RandomForestClassifier

                xs, ys = _load_dataset()
                clf = RandomForestClassifier(
                    n_estimators=60,
                    max_depth=10,
                    min_samples_leaf=2,
                    random_state=42,
                    n_jobs=-1,
                )
                clf.fit(xs, ys)
                _model_meta.update(
                    rows=len(xs),
                    classes=sorted(set(ys)),
                    features=list(FEATURES),
                    # Training-data ranges, used to warn (not block) when a
                    # prediction input extrapolates beyond what the model saw.
                    feature_ranges={
                        f: (min(row[i] for row in xs), max(row[i] for row in xs))
                        for i, f in enumerate(FEATURES)
                    },
                    crop_stats=_crop_stats(xs, ys),
                )
                _model = clf
    return _model


def predict_top3(temperature, humidity, rainfall):
    """Top-3 crops with confidence for exactly the 3 trained features."""
    model = get_model()
    proba = model.predict_proba([[temperature, humidity, rainfall]])[0]
    ranked = sorted(zip(model.classes_, proba), key=lambda p: p[1], reverse=True)[:3]
    inputs = dict(zip(FEATURES, (temperature, humidity, rainfall)))
    crop_stats = _model_meta.get("crop_stats") or {}
    results = []
    for crop, confidence in ranked:
        crop = str(crop)
        fit = {}
        for feature in FEATURES:
            stat = (crop_stats.get(crop) or {}).get(feature)
            if not stat:
                continue
            value = inputs[feature]
            status = (
                "within" if stat["typical_low"] <= value <= stat["typical_high"]
                else "below" if value < stat["typical_low"] else "above"
            )
            fit[feature] = {
                "value": value,
                "unit": RANGES[feature][2],
                "typical_low": stat["typical_low"],
                "typical_high": stat["typical_high"],
                "median": stat["median"],
                "status": status,
            }
        results.append(
            {
                "crop": crop,
                "confidence": round(float(confidence), 4),
                "info": _CROP_INFO.get(crop, {}),
                # How the entered conditions compare with this crop's
                # typical range in the training data (10th-90th pct).
                "fit": fit,
            }
        )
    return results


def _validate(payload):
    """Return (values dict, error message or None)."""
    if not isinstance(payload, dict):
        return None, "Request body must be a JSON object with temperature, humidity and rainfall."
    values = {}
    for field in FEATURES:
        raw = payload.get(field)
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            return None, f"'{field}' is required."
        if isinstance(raw, bool):
            return None, f"'{field}' must be a number."
        try:
            value = float(raw)
        except (TypeError, ValueError):
            return None, f"'{field}' must be a number."
        if not math.isfinite(value):
            return None, f"'{field}' must be a finite number."
        low, high, unit = RANGES[field]
        if not (low <= value <= high):
            return None, f"'{field}' must be between {low:g} and {high:g} {unit}."
        values[field] = value
    return values, None


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/health")
def health():
    model = get_model()
    return jsonify(
        status="ok",
        model="RandomForestClassifier(n_estimators=60, max_depth=10, min_samples_leaf=2)",
        trained_on="data/crops.csv (bundled, trained once per process)",
        rows=_model_meta.get("rows"),
        features=_model_meta.get("features"),
        classes=_model_meta.get("classes"),
        n_classes=len(model.classes_),
        weather="live-no-key (Open-Meteo + MET Norway)",
    )


@app.route("/api/predict", methods=["POST"])
def predict():
    limited = rate_limited("predict")
    if limited:
        return limited
    payload = request.get_json(silent=True)
    if payload is None:
        if request.data and "json" in (request.content_type or ""):
            return api_error("Invalid input", "Request body is not valid JSON.", 400)
        payload = request.form.to_dict()
    values, error = _validate(payload)
    if error:
        return api_error("Invalid input", error, 400)
    top3 = predict_top3(values["temperature"], values["humidity"], values["rainfall"])
    warnings = []
    for field, (low, high) in (_model_meta.get("feature_ranges") or {}).items():
        if not (low <= values[field] <= high):
            unit = RANGES[field][2]
            warnings.append(
                f"{field}={values[field]:g} {unit} is outside the training "
                f"data range ({low:g}–{high:g} {unit}); treat this "
                "prediction with extra caution."
            )
    return jsonify(
        input=values,
        predictions=top3,
        warnings=warnings,
        note=(
            "Recommendation uses only temperature, humidity and rainfall "
            "(no soil N/P/K or pH). Treat as guidance, not a guarantee — "
            "confirm with local soil testing and your agriculture officer."
        ),
    )


# Live weather WITHOUT any API key: Open-Meteo (geocoding + forecast)
# primary, MET Norway (api.met.no) fallback, optional OPENWEATHER_API_KEY
# as a third fallback. A labelled demo sample is returned only if every
# provider is unreachable. Results are cached in-memory per warm instance
# for 10 minutes (plus CDN Cache-Control), so repeat lookups for the same
# city do not re-hit the providers.
_DEMO_WEATHER = {
    "temperature": 28.0,
    "humidity": 65.0,
    "rainfall": 120.0,
    "description": "demo data (live weather providers unreachable)",
}

_WEATHER_UA = "CropRecommendation/1.0 (github.com/priya12996/crop_recommendation_model)"
_weather_cache = {}
_geocode_cache = {}
_weather_cache_lock = threading.Lock()

_WMO_CODES = {
    0: "clear sky", 1: "mainly clear", 2: "partly cloudy", 3: "overcast",
    45: "fog", 48: "fog", 51: "light drizzle", 53: "drizzle", 55: "dense drizzle",
    61: "slight rain", 63: "moderate rain", 65: "heavy rain",
    71: "slight snow", 73: "moderate snow", 75: "heavy snow",
    80: "rain showers", 81: "rain showers", 82: "violent rain showers",
    95: "thunderstorm", 96: "thunderstorm with hail", 99: "thunderstorm with hail",
}


def _http_get_json(url, params=None, timeout=6):
    if params:
        url = url + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": _WEATHER_UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _geocode(city):
    """City -> place dict via Open-Meteo geocoding (no key).

    Raises LookupError for an unknown place; network errors propagate.
    """
    key = city.lower()
    with _weather_cache_lock:
        hit = _geocode_cache.get(key)
        if hit and hit[0] > time.monotonic():
            return hit[1]
    data = _http_get_json("https://geocoding-api.open-meteo.com/v1/search",
                          {"name": city, "count": 5, "language": "en", "format": "json"})
    results = data.get("results") or []
    if not results:
        raise LookupError(city)
    exact = [r for r in results if str(r.get("name", "")).lower() == key]
    pool = exact or results
    place = next((r for r in pool if r.get("country_code") == "IN"), pool[0])
    resolved = {"city": place.get("name") or city, "country": place.get("country", ""),
                "region": place.get("admin1", ""),
                "latitude": float(place["latitude"]), "longitude": float(place["longitude"])}
    with _weather_cache_lock:
        _geocode_cache[key] = (time.monotonic() + 86400, resolved)
    return resolved


def _weather_open_meteo(lat, lon):
    data = _http_get_json("https://api.open-meteo.com/v1/forecast", {
        "latitude": lat, "longitude": lon, "timezone": "auto", "forecast_days": 7,
        "current": "temperature_2m,relative_humidity_2m,weather_code,precipitation",
        "daily": "precipitation_sum",
    })
    cur = data["current"]
    daily_rain = [v or 0 for v in (data.get("daily") or {}).get("precipitation_sum") or []]
    return {"temperature": cur["temperature_2m"], "humidity": cur["relative_humidity_2m"],
            "rainfall": round(sum(daily_rain), 1),
            "description": _WMO_CODES.get(cur.get("weather_code"), "unknown"),
            "source": "Open-Meteo"}


def _weather_met_no(lat, lon):
    data = _http_get_json("https://api.met.no/weatherapi/locationforecast/2.0/compact",
                          {"lat": round(lat, 4), "lon": round(lon, 4)})
    series = data["properties"]["timeseries"]
    first = series[0]["data"]
    instant = first["instant"]["details"]
    symbol = ((first.get("next_1_hours") or first.get("next_6_hours") or {})
              .get("summary") or {}).get("symbol_code", "")
    # Next-7-days precipitation from non-overlapping coverage windows
    # (next_1_hours hourly at first, then next_6_hours).
    from datetime import datetime, timedelta, timezone
    total, covered_until = 0.0, ""
    for entry in series:
        stamp, body = entry["time"], entry["data"]
        if stamp < covered_until:
            continue
        for field, hours in (("next_1_hours", 1), ("next_6_hours", 6)):
            amount = ((body.get(field) or {}).get("details") or {}).get("precipitation_amount")
            if amount is not None:
                total += amount
                start = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
                covered_until = (start + timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
                break
    base = symbol.split("_")[0]
    description = {"clearsky": "clear sky", "fair": "fair",
                   "partlycloudy": "partly cloudy", "cloudy": "cloudy"}.get(
                       base, base.replace("showers", " showers") or "unknown")
    return {"temperature": instant["air_temperature"],
            "humidity": instant.get("relative_humidity"),
            "rainfall": round(total, 1), "description": description,
            "source": "MET Norway"}


def _weather_openweathermap(city):
    api_key = os.environ.get("OPENWEATHER_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("no OpenWeatherMap key configured")
    data = _http_get_json("https://api.openweathermap.org/data/2.5/weather",
                          {"q": city, "appid": api_key, "units": "metric"})
    rain = data.get("rain") or {}
    return {"temperature": data["main"]["temp"], "humidity": data["main"]["humidity"],
            "rainfall": rain.get("1h", rain.get("3h", 0.0)),
            "description": (data.get("weather") or [{}])[0].get("description", ""),
            "source": "OpenWeatherMap"}


def _fetch_weather_city(city):
    """Live weather payload (demo=False) or None if every provider failed.

    Raises LookupError for an unknown city. ``rainfall`` is the forecast
    precipitation total for the next 7 days -- the closest live proxy for
    the model's seasonal-rainfall input; the UI tells the user to adjust.
    """
    key = city.lower()
    with _weather_cache_lock:
        hit = _weather_cache.get(key)
        if hit and hit[0] > time.monotonic():
            return dict(hit[1])
    place = _geocode(city)
    payload = None
    for provider in (_weather_open_meteo, _weather_met_no):
        try:
            payload = provider(place["latitude"], place["longitude"])
            break
        except Exception:
            continue
    if payload is None:
        try:
            payload = _weather_openweathermap(city)
        except Exception:
            return None
    payload.update({"city": place["city"], "country": place["country"],
                    "region": place["region"], "demo": False,
                    "note": (f"Live weather from {payload['source']} (no API key needed). "
                             "Rainfall filled is the next-7-days forecast total, not "
                             "seasonal rainfall — adjust it to your season before predicting.")})
    with _weather_cache_lock:
        _weather_cache[key] = (time.monotonic() + 600, payload)
    return dict(payload)


@app.route("/api/weather")
def weather():
    limited = rate_limited("weather")
    if limited:
        return limited
    city, city_error = clean_city(request.args.get("city"))
    if city_error:
        return api_error("Invalid input", city_error, 400)
    try:
        payload = _fetch_weather_city(city)
    except LookupError:
        return api_error("City not found", f"No place named '{city}' was found. Check the spelling, or enter values manually.", 404)
    except Exception:
        payload = None
    if payload is None:
        resp = jsonify(city=city, source="demo", demo=True,
                       note="Demo sample: live weather providers are unreachable right now.",
                       **_DEMO_WEATHER)
        resp.headers["Cache-Control"] = "public, max-age=30, s-maxage=60, stale-while-revalidate=600"
        return resp
    resp = jsonify(payload)
    resp.headers["Cache-Control"] = "public, max-age=60, s-maxage=300, stale-while-revalidate=600"
    return resp


@app.errorhandler(404)
def not_found(_exc):
    if request.path.startswith("/api/"):
        return api_error("Not found", f"No such endpoint: {request.path}", 404)
    return render_template("index.html"), 404


@app.errorhandler(405)
def method_not_allowed(exc):
    if request.path.startswith("/api/"):
        resp, status = api_error(
            "Method not allowed",
            f"{request.method} is not allowed on {request.path}.", 405)
        if getattr(exc, "valid_methods", None):
            resp.headers["Allow"] = ", ".join(exc.valid_methods)
        return resp, status
    return api_error("Method not allowed", f"{request.method} is not allowed here.", 405)


@app.errorhandler(413)
def payload_too_large(_exc):
    return api_error("Payload too large", "Request body exceeds the size limit.", 413)


@app.errorhandler(500)
def internal_error(_exc):
    if request.path.startswith("/api/"):
        return api_error("Internal server error", "Something went wrong. Please try again.", 500)
    return render_template("index.html"), 500


if __name__ == "__main__":
    # Local development only; production uses the Vercel entry point
    # (api/index.py) or gunicorn. Debug stays off unless explicitly enabled.
    app.run(
        host="127.0.0.1",
        port=int(os.environ.get("PORT", "5000")),
        debug=os.environ.get("FLASK_DEBUG") == "1",
    )
