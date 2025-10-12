# app.py
from flask import Flask, render_template, request
import sys
sys.path.append('../src')
from predict import predict_crop

app = Flask(__name__)

@app.route('/', methods=['GET', 'POST'])
def index():
    crop = None
    if request.method == 'POST':
        N = float(request.form['N'])
        P = float(request.form['P'])
        K = float(request.form['K'])
        temperature = float(request.form['temperature'])
        humidity = float(request.form['humidity'])
        ph = float(request.form['ph'])
        rainfall = float(request.form['rainfall'])

        crop = predict_crop(N, P, K, temperature, humidity, ph, rainfall)
    return render_template('index.html', crop=crop)

if __name__ == '__main__':
    app.run(debug=True)
