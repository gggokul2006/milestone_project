import os
import pickle
import requests
import numpy as np
from tensorflow import keras
from tensorflow.keras import layers
from sklearn.preprocessing import StandardScaler
from sklearn.model_selection import train_test_split

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

FIREBASE_URL = "https://solar-flip-2027-default-rtdb.firebaseio.com"

MODEL_PATH = os.path.join(BASE_DIR, "lstm_fault_model.keras")
SCALER_PATH = os.path.join(BASE_DIR, "scaler.pkl")

FEATURE_NAMES = [
    "temperature_c",
    "humidity_pct",
    "ldr_raw",
    "current_a",
    "voltage_v"
]

SEQUENCE_LENGTH = 5


print("====================================")
print("SolarFlip LSTM Training")
print("====================================")

print("Downloading Firebase sensor data...")

url = FIREBASE_URL + "/solar_panel/sensor_readings.json"

response = requests.get(url, timeout=30)

if response.status_code != 200:
    print("Firebase download failed:", response.status_code)
    print(response.text)
    raise SystemExit

data = response.json()

if not data:
    print("No sensor data found in Firebase.")
    raise SystemExit

print("Firebase data downloaded.")
print("Total readings:", len(data))


rows = []

for key, value in data.items():

    if not isinstance(value, dict):
        continue

    try:
        row = {
            "timestamp": int(value.get("timestamp", key)),
            "temperature_c": float(value.get("temperature_c", 0)),
            "humidity_pct": float(value.get("humidity_pct", 0)),
            "ldr_raw": float(value.get("ldr_raw", 0)),
            "current_a": float(value.get("current_a", 0)),
            "voltage_v": float(value.get("voltage_v", 0)),
            "servo_active": bool(value.get("servo_active", False))
        }

        rows.append(row)

    except Exception:
        continue


rows.sort(key=lambda x: x["timestamp"])

print("Valid readings:", len(rows))

if len(rows) < SEQUENCE_LENGTH + 5:
    print("Not enough sensor readings for training.")
    print("Need more Firebase readings.")
    raise SystemExit


X_raw = np.array(
    [
        [row[name] for name in FEATURE_NAMES]
        for row in rows
    ],
    dtype=np.float32
)


labels_raw = np.array(
    [
        1 if row["servo_active"] else 0
        for row in rows
    ],
    dtype=np.float32
)


print("Normal readings:", int(np.sum(labels_raw == 0)))
print("Cleaning readings:", int(np.sum(labels_raw == 1)))


if len(np.unique(labels_raw)) < 2:
    print()
    print("ERROR: Only one class is available.")
    print("Firebase must contain both:")
    print("servo_active = false")
    print("servo_active = true")
    print()
    print("Run the ESP32 and perform at least one cleaning cycle.")
    raise SystemExit


scaler = StandardScaler()

X_scaled = scaler.fit_transform(X_raw)


X = []
y = []


for i in range(SEQUENCE_LENGTH, len(X_scaled) + 1):

    start = i - SEQUENCE_LENGTH
    end = i

    sequence = X_scaled[start:end]

    label = labels_raw[end - 1]

    X.append(sequence)
    y.append(label)


X = np.array(X, dtype=np.float32)
y = np.array(y, dtype=np.float32)


print("Sequences created:", len(X))
print("Sequence shape:", X.shape)


if len(np.unique(y)) < 2:
    print("ERROR: Sequence data contains only one class.")
    print("Need both cleaning and normal sequences.")
    raise SystemExit


try:

    X_train, X_test, y_train, y_test = train_test_split(
        X,
        y,
        test_size=0.2,
        random_state=42,
        stratify=y
    )

except ValueError:

    print("Could not create stratified split.")
    print("Using normal random split instead.")

    X_train, X_test, y_train, y_test = train_test_split(
        X,
        y,
        test_size=0.2,
        random_state=42
    )


print("Training samples:", len(X_train))
print("Testing samples:", len(X_test))


model = keras.Sequential([
    layers.Input(
        shape=(SEQUENCE_LENGTH, len(FEATURE_NAMES))
    ),

    layers.LSTM(32),

    layers.Dropout(0.2),

    layers.Dense(16, activation="relu"),

    layers.Dense(1, activation="sigmoid")
])


model.compile(
    optimizer="adam",
    loss="binary_crossentropy",
    metrics=["accuracy"]
)


model.summary()


print()
print("Training LSTM...")
print()


history = model.fit(
    X_train,
    y_train,
    validation_data=(X_test, y_test),
    epochs=30,
    batch_size=16,
    verbose=1
)


loss, accuracy = model.evaluate(
    X_test,
    y_test,
    verbose=0
)


print()
print("====================================")
print("Training completed")
print("====================================")
print("Test loss:", float(loss))
print("Test accuracy:", float(accuracy))


model.save(MODEL_PATH)


bundle = {
    "scaler": scaler,
    "sequence_length": SEQUENCE_LENGTH,
    "feature_names": FEATURE_NAMES
}


with open(SCALER_PATH, "wb") as f:
    pickle.dump(bundle, f)


print()
print("Model saved:")
print(MODEL_PATH)

print()
print("Scaler saved:")
print(SCALER_PATH)

print()
print("LSTM training finished successfully.")