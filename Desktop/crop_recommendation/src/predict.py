# predict.py
import pickle
import pandas as pd
import os

def predict_crop(temperature, humidity, rainfall):
    # Load model
    MODEL_PATH = 'c:/Users/priya/Desktop/crop_recommendation/models/model.pkl'
    with open(MODEL_PATH, 'rb') as f:
        model = pickle.load(f)

    # Use a DataFrame with the same column names as training
    data = pd.DataFrame([[temperature, humidity, rainfall]],
                        columns=['temperature', 'humidity', 'rainfall'])

    # Predict
    prediction = model.predict(data)
    return prediction[0]


if __name__ == "__main__":
    print(predict_crop(20.7, 82, 202))
    print(predict_crop(25.0, 70, 150))
