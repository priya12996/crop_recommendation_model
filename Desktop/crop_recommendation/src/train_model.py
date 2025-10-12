import pandas as pd
from sklearn.model_selection import train_test_split, cross_val_score
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix
import pickle
import os


BASE_DIR = os.path.dirname(os.path.abspath(__file__))        
DATA_PATH = os.path.join(BASE_DIR, '../data/crops.csv')      
MODEL_PATH = os.path.join(BASE_DIR, '../models/model.pkl')   


df = pd.read_csv(DATA_PATH)


X = df[[ 'temperature', 'humidity','rainfall']]
y = df['label']


X_train, X_test, y_train, y_test = train_test_split(
    X, y, test_size=0.2, random_state=42, stratify=y
)


model = RandomForestClassifier(
    n_estimators=200,  
    max_depth=None,
    random_state=42
)
model.fit(X_train, y_train)


y_pred = model.predict(X_test)
test_acc = accuracy_score(y_test, y_pred)
print(f" Model trained successfully!")
print(f" Test accuracy: {test_acc:.4f}")






cv_scores = cross_val_score(model, X, y, cv=5)
print(f"\n🔍 Cross-validation accuracy (5-fold): {cv_scores.mean():.4f}")

os.makedirs(os.path.dirname(MODEL_PATH), exist_ok=True)

with open(MODEL_PATH, 'wb') as f:
    pickle.dump(model, f)
print(f"💾 Model saved successfully at: {MODEL_PATH}")
