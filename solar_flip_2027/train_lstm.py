
import pickle
import numpy as np
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import classification_report, confusion_matrix
import tensorflow as tf
from tensorflow import keras
from tensorflow.keras import layers

from generate_dataset import generate_dataset, SEQUENCE_LENGTH, FEATURE_NAMES

RANDOM_SEED = 42
tf.random.set_seed(RANDOM_SEED)
np.random.seed(RANDOM_SEED)


def build_model(sequence_length, n_features):
    model = keras.Sequential([
        layers.Input(shape=(sequence_length, n_features)),
        layers.LSTM(32, return_sequences=True),
        layers.Dropout(0.2),
        layers.LSTM(16),
        layers.Dropout(0.2),
        layers.Dense(8, activation="relu"),
        layers.Dense(1, activation="sigmoid"),
    ])
    model.compile(
        optimizer=keras.optimizers.Adam(learning_rate=1e-3),
        loss="binary_crossentropy",
        metrics=["accuracy"],
    )
    return model


def main():
    print("Generating synthetic dataset...")
    X, y = generate_dataset()
    n_samples, seq_len, n_features = X.shape
    print(f"X shape: {X.shape}, y shape: {y.shape}")

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=RANDOM_SEED, stratify=y
    )

    # Fit a scaler on the TRAINING data only (flatten timesteps to fit,
    # then reshape back). The same scaler must be used later at inference
    # time in the GUI so live readings are normalized identically.
    scaler = StandardScaler()
    X_train_flat = X_train.reshape(-1, n_features)
    scaler.fit(X_train_flat)

    def scale(X):
        shape = X.shape
        return scaler.transform(X.reshape(-1, n_features)).reshape(shape)

    X_train_s = scale(X_train)
    X_test_s = scale(X_test)

    model = build_model(seq_len, n_features)
    model.summary()

    early_stop = keras.callbacks.EarlyStopping(
        monitor="val_loss", patience=8, restore_best_weights=True
    )

    history = model.fit(
        X_train_s, y_train,
        validation_split=0.15,
        epochs=10,
        batch_size=64,
        callbacks=[early_stop],
        verbose=2,
    )

    print("\nEvaluating on held-out test set...")
    loss, acc = model.evaluate(X_test_s, y_test, verbose=0)
    print(f"Test loss: {loss:.4f}  Test accuracy: {acc:.4f}")

    y_pred_prob = model.predict(X_test_s, verbose=0).ravel()
    y_pred = (y_pred_prob >= 0.5).astype(int)
    print("\nClassification report:")
    print(classification_report(y_test, y_pred, target_names=["normal(0)", "problem(1)"]))
    print("Confusion matrix:")
    print(confusion_matrix(y_test, y_pred))

    model.save("lstm_fault_model.keras")
    with open("scaler.pkl", "wb") as f:
        pickle.dump({"scaler": scaler, "sequence_length": seq_len,
                     "feature_names": FEATURE_NAMES}, f)

    print("\nSaved lstm_fault_model.keras and scaler.pkl")


if __name__ == "__main__":
    main()
