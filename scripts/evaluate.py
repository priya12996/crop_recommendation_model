"""Reproduce the README model-card metrics.

Compares the original configuration (200 trees, unlimited depth — the one
that produced the 22.3 MiB model.pkl) with the shipped configuration
(60 trees, depth 10, min_samples_leaf=2) on the same stratified hold-out
split and 5-fold CV. Run:  python scripts/evaluate.py
"""
import csv
import os
import pickle
import time

import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import StratifiedKFold, cross_val_score, train_test_split

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FEATURES = ("temperature", "humidity", "rainfall")

with open(os.path.join(BASE, "data", "crops.csv"), newline="", encoding="utf-8") as fh:
    rows = list(csv.DictReader(fh))
X = np.array([[float(r[f]) for f in FEATURES] for r in rows])
y = np.array([r["label"] for r in rows])
X_tr, X_te, y_tr, y_te = train_test_split(
    X, y, test_size=0.2, random_state=42, stratify=y
)

for name, kw in [
    ("original 200 trees / unlimited depth", dict(n_estimators=200, max_depth=None)),
    ("shipped   60 trees / depth 10 / min_leaf 2",
     dict(n_estimators=60, max_depth=10, min_samples_leaf=2)),
]:
    start = time.time()
    model = RandomForestClassifier(random_state=42, n_jobs=-1, **kw).fit(X_tr, y_tr)
    train_s = time.time() - start
    proba = model.predict_proba(X_te)
    top3 = np.argsort(proba, axis=1)[:, -3:]
    top3_acc = np.mean([y_te[i] in model.classes_[top3[i]] for i in range(len(y_te))])
    cv = cross_val_score(
        RandomForestClassifier(random_state=42, n_jobs=-1, **kw), X, y,
        cv=StratifiedKFold(5, shuffle=True, random_state=42),
    )
    print(
        f"{name}: hold-out={model.score(X_te, y_te):.4f} top3={top3_acc:.4f} "
        f"cv5={cv.mean():.4f}+/-{cv.std():.4f} "
        f"pickle={len(pickle.dumps(model)) / 1024:.0f} KiB train={train_s:.2f}s"
    )
