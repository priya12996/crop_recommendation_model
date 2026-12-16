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
  * Hardcoded OpenWeatherMap / Plant.id API keys — removed. Weather uses
    the ``OPENWEATHER_API_KEY`` environment variable only, with a clearly
    labelled demo fallback when it is not set. Plant.id disease detection
    is not carried over (it needs a paid key; see README).
"""

import csv
import json
import os
import threading
import urllib.error
import urllib.parse
import urllib.request

from flask import Flask, jsonify, render_template, request

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_PATH = os.path.join(BASE_DIR, "data", "crops.csv")

app = Flask(__name__)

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
                )
                _model = clf
    return _model


def predict_top3(temperature, humidity, rainfall):
    """Top-3 crops with confidence for exactly the 3 trained features."""
    model = get_model()
    proba = model.predict_proba([[temperature, humidity, rainfall]])[0]
    ranked = sorted(zip(model.classes_, proba), key=lambda p: p[1], reverse=True)[:3]
    results = []
    for crop, confidence in ranked:
        results.append(
            {
                "crop": str(crop),
                "confidence": round(float(confidence), 4),
                "info": _CROP_INFO.get(str(crop), {}),
            }
        )
    return results


def _validate(payload):
    """Return (values dict, error message or None)."""
    values = {}
    for field in FEATURES:
        raw = payload.get(field) if isinstance(payload, dict) else None
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            return None, f"'{field}' is required."
        try:
            value = float(raw)
        except (TypeError, ValueError):
            return None, f"'{field}' must be a number."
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
        weather="live" if os.environ.get("OPENWEATHER_API_KEY") else "demo-fallback",
    )


@app.route("/api/predict", methods=["POST"])
def predict():
    payload = request.get_json(silent=True)
    if payload is None:
        payload = request.form.to_dict()
    values, error = _validate(payload)
    if error:
        return jsonify(error=error), 400
    top3 = predict_top3(values["temperature"], values["humidity"], values["rainfall"])
    return jsonify(
        input=values,
        predictions=top3,
        note=(
            "Recommendation uses only temperature, humidity and rainfall "
            "(no soil N/P/K or pH). Treat as guidance, not a guarantee — "
            "confirm with local soil testing and your agriculture officer."
        ),
    )


# Demo weather shown only when OPENWEATHER_API_KEY is not configured.
# Clearly labelled as demo in the response and in the UI; never presented
# as a live reading.
_DEMO_WEATHER = {
    "temperature": 28.0,
    "humidity": 65.0,
    "rainfall": 120.0,
    "description": "demo data (no API key configured)",
}


@app.route("/api/weather")
def weather():
    city = (request.args.get("city") or "").strip()
    if not city:
        return jsonify(error="'city' query parameter is required, e.g. /api/weather?city=Bijnor"), 400

    api_key = os.environ.get("OPENWEATHER_API_KEY", "").strip()
    if not api_key:
        return jsonify(city=city, source="demo", demo=True, **_DEMO_WEATHER)

    query = urllib.parse.urlencode(
        {"q": city, "appid": api_key, "units": "metric"}
    )
    url = f"https://api.openweathermap.org/data/2.5/weather?{query}"
    try:
        with urllib.request.urlopen(url, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return jsonify(error=f"City '{city}' not found."), 404
        return jsonify(error="Weather service error. Please enter values manually."), 502
    except (urllib.error.URLError, TimeoutError, ValueError):
        return jsonify(error="Weather service unreachable. Please enter values manually."), 502

    rain = data.get("rain") or {}
    return jsonify(
        city=data.get("name", city),
        source="openweathermap",
        demo=False,
        temperature=data.get("main", {}).get("temp"),
        humidity=data.get("main", {}).get("humidity"),
        # OpenWeatherMap reports recent rain volume, not seasonal rainfall;
        # the UI warns the user to adjust this before predicting.
        rainfall=rain.get("1h", rain.get("3h", 0.0)),
        description=(data.get("weather") or [{}])[0].get("description", ""),
        note="Rainfall here is recent rain volume, not seasonal total — adjust before predicting.",
    )


@app.errorhandler(404)
def not_found(_exc):
    if request.path.startswith("/api/"):
        return jsonify(error="Not found."), 404
    return render_template("index.html"), 404


if __name__ == "__main__":
    # Local development only; production uses the Vercel entry point
    # (api/index.py) or gunicorn. Debug stays off unless explicitly enabled.
    app.run(
        host="127.0.0.1",
        port=int(os.environ.get("PORT", "5000")),
        debug=os.environ.get("FLASK_DEBUG") == "1",
    )
