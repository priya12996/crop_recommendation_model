# 🌾 Crop Recommendation Model

**Live demo:** 🟢 [crop-recommendation-model.vercel.app](https://crop-recommendation-model.vercel.app)

A RandomForest model that recommends the **top-3 crops** for given
temperature, humidity and rainfall, with confidence scores, a per-crop
"how your conditions compare" fit check (your values vs each crop's typical
10th–90th percentile range in the training data — descriptive statistics of
`data/crops.csv`, not agronomy advice), and practical
guidance cards (fertilizer, pest management, crop rotation, soil & season)
for the top recommendation. English/Hindi UI toggle, mobile-friendly.

## What changed in this upgrade

This repo previously contained only a `Desktop/` folder with **two
unconnected Flask apps**, neither of which ran:

| Problem before | Fix now |
|---|---|
| ML app called `predict_crop(...)` with 7 arguments (N, P, K, temperature, humidity, pH, rainfall) but the function takes 3 → `TypeError` | Form/API ask only for the 3 features the model was trained on |
| Hardcoded Windows path `c:/Users/priya/Desktop/.../model.pkl` | No pickle at runtime — model trains once from bundled `data/crops.csv` (see Model card) |
| 22.3 MiB pickle reloaded on **every request** | Lazy singleton: trained once per process (~0.2 s), then reused |
| No `templates/` anywhere → both apps crashed on `/` | Real frontend in `templates/` + `static/` |
| Dashboard app (`Desktop/py/app.py`) never used the model; hardcoded lookup only | Lookup tables merged in as guidance cards for all 22 crops |
| **Hardcoded OpenWeatherMap + Plant.id API keys in source** | Removed. Weather key comes from `OPENWEATHER_API_KEY` env var, with a clearly labelled demo fallback |

> ⚠️ **Key rotation required:** the old OpenWeatherMap and Plant.id keys are
> still in this repo's **git history** (in `Desktop/py/app.py`), even though
> the new code does not contain them. They must be revoked/rotated in the
> OpenWeatherMap and Plant.id dashboards and never reused. New keys belong
> only in environment variables (see `.env.example`), never in code or chat.
>
> The old `Desktop/` folder is kept untouched for reference; the runnable
> app is now at the repo root. Plant.id disease detection was **not**
> carried over — it needs a paid API key and belongs in a separate feature
> with the key in env vars only.

## Architecture

```
app.py                  Single Flask app: UI route + JSON API + model
api/index.py            Vercel Python serverless entry point (exposes `app`)
templates/index.html    Frontend (form, weather auto-fill, Hindi toggle)
static/style.css        Styling (mobile-friendly)
static/app.js           Fetch logic, top-3 cards + confidence bars
data/crops.csv          Training data (2,200 rows, 22 crops) — copied from
                        Desktop/crop_recommendation/data/crops.csv
scripts/evaluate.py     Reproduces the model-card metrics below
tests/test_app.py       Smoke tests (stdlib unittest)
vercel.json             Rewrites all routes to the serverless function;
                        bundles data/templates/static via includeFiles
requirements.txt        Flask, scikit-learn, numpy (no pandas at inference),
                        gunicorn (for non-Vercel hosts)
Desktop/                Original code, kept for reference (not deployed)
```

**API**

| Endpoint | Description |
|---|---|
| `GET /` | Web UI |
| `GET /api/health` | Status, model config, rows/classes, weather mode (`live-no-key`) |
| `POST /api/predict` | Body `{"temperature": 20.9, "humidity": 82, "rainfall": 203}` → top-3 crops with confidence, guidance info and a `fit` comparison (value vs typical range + within/below/above per feature). Validated inputs, friendly 400 errors |
| `GET /api/weather?city=Bijnor` | LIVE current weather, no API key needed (Open-Meteo primary, MET Norway fallback; cached 10 min/city). Labelled demo sample only if every provider is unreachable |

Note: the rainfall filled by the weather button is the **next-7-days
forecast precipitation total**, not seasonal rainfall — the UI/API warn
to adjust the rainfall field to your season before predicting. Predict
responses also carry `warnings` when an input is outside the training
data range (extrapolation), without blocking the prediction.

## Model card

- **Algorithm:** `RandomForestClassifier(n_estimators=60, max_depth=10, min_samples_leaf=2, random_state=42)`
- **Training data:** `data/crops.csv` — 2,200 rows, exactly 100 per crop,
  **22 classes**: apple, banana, blackgram, chickpea, coconut, coffee,
  cotton, grapes, jute, kidneybeans, lentil, maize, mango, mothbeans,
  mungbean, muskmelon, orange, papaya, pigeonpeas, pomegranate, rice,
  watermelon.
- **Features (only 3):** `temperature` (°C, dataset range 8.8–43.7),
  `humidity` (%, 14.3–100.0), `rainfall` (mm, 20.2–298.6).
  **No soil N/P/K, no pH** — the original form asked for them but the model
  never used them, so they are not collected. This is the model's biggest
  limitation: real crop choice depends heavily on soil.
- **Why train-on-startup instead of shipping the pickle:** the original
  `model.pkl` is 22.3 MiB (200 trees, unlimited depth), is a binary that
  can't be pushed through this repo's file-upload flow, and pickles break
  across scikit-learn versions. Training the smaller config on 2,200 rows
  takes ~0.2 s, so the app trains once per process (lazy singleton) from
  the 96 KB CSV and needs no binary at all. The old pickle remains in
  `Desktop/crop_recommendation/models/` for reference only.
- **Metrics** (stratified 80/20 hold-out, seed 42; 5-fold CV; reproduce
  with `python scripts/evaluate.py`):

  | Config | Hold-out acc. | Top-3 acc. | 5-fold CV | Pickle size |
  |---|---|---|---|---|
  | Original: 200 trees, unlimited depth | 0.9318 | 0.9977 | 0.9173 ± 0.0093 | ~22.3 MiB |
  | **Shipped: 60 trees, depth 10, min-leaf 2** | **0.9341** | **0.9977** | **0.9205 ± 0.0075** | ~3.5 MiB (not shipped) |

  The smaller model is as accurate as the original on this dataset —
  the extra trees/depth were mostly memorising. The shipped model is
  trained on all 2,200 rows at runtime; metrics above are from the
  held-out evaluation of the same configuration.
- **Limitations:** only 3 weather features; dataset is a clean, balanced,
  textbook-style dataset (not field data from any specific region);
  confidence is the forest's vote share, not a calibrated probability;
  guidance cards are general information, not agronomic prescriptions.
  Always confirm with soil testing and a local agriculture officer.

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python app.py                    # http://127.0.0.1:5000
```

Weather is live with no key at all (Open-Meteo + MET Norway).
`OPENWEATHER_API_KEY` is only an optional third fallback.

Tests: `python -m unittest discover -s tests`
Metrics: `python scripts/evaluate.py`

## Deploy on Vercel

1. Sign in to [vercel.com](https://vercel.com) with GitHub and import this
   repository (framework preset: **Other**; root directory: repo root).
2. No env vars needed — weather is live without a key. (Optional:
   `OPENWEATHER_API_KEY` as a third fallback, **new** key only.)
3. Deploy. `vercel.json` routes everything to `api/index.py`, which
   exposes the Flask app; `data/`, `templates/` and `static/` are bundled
   via `includeFiles`.
4. Replace the "Live demo" placeholder at the top of this README with the
   deployment URL.

**Honest serverless note:** scikit-learn + numpy + scipy are heavy
dependencies. The model itself is no longer the problem (no 22 MiB
pickle, ~0.2 s training), but the dependency bundle and cold-start import
time on Vercel's Python runtime are the risk to verify on first deploy.
If the bundle or cold starts are a problem, the same code runs unchanged
on a small always-on host, e.g. Render with start command
`gunicorn app:app` — gunicorn is already in `requirements.txt`.

## Tech

Python · Flask · scikit-learn (RandomForest) · NumPy · vanilla JS/CSS ·
Open-Meteo + MET Norway live weather (no key) · Vercel Python serverless

## Hardening (Dec 2026)

- **Validation:** `POST /api/predict` enforces temperature −10…60 °C,
  humidity 0…100 %, rainfall 0…1000 mm (booleans/NaN/inf rejected);
  `GET /api/weather` sanitises `city` (≤80 chars, letters/spaces/`.,'-`
  only). Every API error is `{"error": "...", "detail": "..."}` with
  400/404/405/413/429/502 as appropriate.
- **Rate limit:** per-instance in-memory, 60 predict + 60 weather
  requests/min/client. Honest limit: serverless instances each count
  separately and cold starts reset it — it blunts bursts, it is not a
  global quota (use Vercel Firewall / Upstash for a hard limit).
- **Caching/headers:** weather `Cache-Control: public, max-age=60,
  s-maxage=300, stale-while-revalidate=600`; predict/health `no-store`;
  security headers (`nosniff`, `X-Frame-Options: DENY`, referrer +
  permissions policies) via Flask and `vercel.json`. Static assets get
  1 h + stale-while-revalidate — **not** `immutable`, because filenames
  are not content-hashed and immutable would serve stale JS/CSS.
- **Weather:** live without a key (Open-Meteo → MET Norway → optional
  OpenWeatherMap key), cached in-memory 10 min per city + CDN headers;
  frontend fetches time out after 15 s, and predict inputs are
  range-checked in the browser before submitting. ⚠️ The old
  OpenWeatherMap/Plant.id keys remain in git history and must be
  revoked/rotated in their dashboards and never reused.
