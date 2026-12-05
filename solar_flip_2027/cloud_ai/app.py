import os
import pickle
from flask import Flask, request, jsonify
from flask_cors import CORS
import numpy as np
from tensorflow import keras

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

MODEL_PATH = os.path.join(BASE_DIR, "lstm_fault_model.keras")
SCALER_PATH = os.path.join(BASE_DIR, "scaler.pkl")

THRESHOLD = float(os.environ.get("PROBLEM_THRESHOLD", "0.5"))

print("MODEL PATH:", MODEL_PATH)
print("MODEL EXISTS:", os.path.exists(MODEL_PATH))

print("SCALER PATH:", SCALER_PATH)
print("SCALER EXISTS:", os.path.exists(SCALER_PATH))

app = Flask(__name__)
CORS(app)

try:
    model = keras.models.load_model(MODEL_PATH)
    print("LSTM MODEL LOADED OK")
except Exception as e:
    print("MODEL LOAD FAILED:", e)
    raise

try:
    with open(SCALER_PATH, "rb") as f:
        bundle = pickle.load(f)

    scaler = bundle["scaler"]
    sequence_length = int(bundle["sequence_length"])
    feature_names = bundle["feature_names"]

    print("SCALER LOADED OK")
    print("SEQUENCE LENGTH:", sequence_length)
    print("FEATURES:", feature_names)

except Exception as e:
    print("SCALER LOAD FAILED:", e)
    raise


@app.get("/")
def health():
    return jsonify({
        "service": "SolarFlip Cloud LSTM",
        "status": "ok",
        "sequence_length": sequence_length,
        "features": feature_names
    })


@app.post("/predict")
def predict():
    body = request.get_json(silent=True) or {}

    seq = body.get("sequence")

    if not isinstance(seq, list):
        return jsonify({
            "error": "sequence must be a list"
        }), 400

    if len(seq) != sequence_length:
        return jsonify({
            "error": f"sequence must contain exactly {sequence_length} readings"
        }), 400

    try:
        X = np.array(
            [[
                float(row[name])
                for name in feature_names
            ] for row in seq],
            dtype=np.float32
        )

        X = X.reshape(
            -1,
            len(feature_names)
        )

        Xs = scaler.transform(X)

        Xs = Xs.reshape(
            1,
            sequence_length,
            len(feature_names)
        )

        prediction = model.predict(
            Xs,
            verbose=0
        )

        probability = float(
            prediction.ravel()[0]
        )

        status = (
            "CLEANING_REQUIRED"
            if probability >= THRESHOLD
            else "MONITORING"
        )

        return jsonify({
            "probability": probability,
            "status": status,
            "threshold": THRESHOLD
        })

    except Exception as exc:
        print("PREDICTION ERROR:", exc)

        return jsonify({
            "error": str(exc)
        }), 400


if __name__ == "__main__":
    port = int(
        os.environ.get(
            "PORT",
            "8080"
        )
    )

    print("Starting SolarFlip Cloud AI...")
    print("Port:", port)

    app.run(
        host="0.0.0.0",
        port=port,
        debug=False
    )