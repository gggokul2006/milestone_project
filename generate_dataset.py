"""
generate_dataset.py
--------------------------------------------------------------
Builds a synthetic time-series dataset matching the ESP32 sensor hub's
/status payload:  {temperature_c, humidity_pct, ldr_raw, current_a, voltage_v}

LABEL RULE (binary classification target):
    label = 1  ("PROBLEM -> trigger")
        when  LDR == 0  (covered / dark)
          AND current_a is essentially 0   (no current draw)
          AND voltage_v is essentially 0   (no voltage present)

    label = 0  ("OK -> do nothing")
        every other combination, including the case explicitly called out
        as safe: LDR == 1 (light detected) with voltage_v == 0.

Temperature and humidity are NOT part of the rule -- they're included as
inputs anyway so the LSTM has to learn to ignore irrelevant channels,
same as it would have to on real noisy sensor data.

Each "sample" is a short sequence (SEQUENCE_LENGTH consecutive readings,
mimicking a rolling window polled from /status every couple of seconds)
rather than a single instant, since an LSTM is a sequence model. Within a
sequence the underlying state (ldr / "powered or not") is held fixed and
only realistic sensor jitter is added, which is how a real rolling window
off actual hardware would look.
"""

import numpy as np
import pandas as pd

# ---------------------- CONFIG ----------------------
SEQUENCE_LENGTH = 5          # timesteps per sample (rolling window size)
N_SAMPLES = 6000             # total sequences to generate
RANDOM_SEED = 42

CURRENT_EPS = 0.05           # "essentially 0" thresholds used to LABEL data
VOLTAGE_EPS = 0.3            # (the trained model does NOT see these thresholds,
                              #  it has to learn the boundary from data)

FEATURE_NAMES = ["temperature_c", "humidity_pct", "ldr_raw", "current_a", "voltage_v"]

rng = np.random.default_rng(RANDOM_SEED)


def _make_problem_sequence():
    """LDR=0 (covered), current & voltage ~0 the whole window -> label 1"""
    base_temp = rng.uniform(20, 45)
    base_hum = rng.uniform(20, 90)
    seq = []
    for _ in range(SEQUENCE_LENGTH):
        temp = base_temp + rng.normal(0, 0.3)
        hum = base_hum + rng.normal(0, 0.5)
        ldr = 0
        current = rng.uniform(0.0, CURRENT_EPS * 0.6)   # tiny ADC noise, bounded < eps
        voltage = rng.uniform(0.0, VOLTAGE_EPS * 0.6)   # tiny ADC noise, bounded < eps
        seq.append([temp, hum, ldr, current, voltage])
    return seq, 1


def _make_normal_sequence():
    """
    Anything that is NOT (ldr==0 & current~0 & voltage~0).
    We deliberately generate several sub-cases so the model sees the full
    space of "OK" situations, including ones that are close to the boundary
    (e.g. ldr=0 but current/voltage present -> still OK; or ldr=1 with
    voltage=0, the case you called out explicitly as "no problem").
    """
    base_temp = rng.uniform(20, 45)
    base_hum = rng.uniform(20, 90)

    subcase = rng.integers(0, 4)
    if subcase == 0:
        # LDR=1, voltage=0 (your explicit "no problem" case), current also ~0
        ldr = 1
        cur_level = abs(rng.normal(0, 0.02))
        volt_level = abs(rng.normal(0, 0.08))
    elif subcase == 1:
        # LDR=1, system powered normally
        ldr = 1
        cur_level = rng.uniform(0.5, 4.5)
        volt_level = rng.uniform(2.0, 14.0)
    elif subcase == 2:
        # LDR=0 (dark) but system IS powered -> not a problem, just night time
        ldr = 0
        cur_level = rng.uniform(0.5, 4.5)
        volt_level = rng.uniform(2.0, 14.0)
    else:
        # LDR=0, only ONE of current/voltage is ~0 (not both) -> still OK
        ldr = 0
        if rng.random() < 0.5:
            cur_level = abs(rng.normal(0, 0.01))
            volt_level = rng.uniform(2.0, 14.0)
        else:
            cur_level = rng.uniform(0.5, 4.5)
            volt_level = abs(rng.normal(0, 0.05))

    # keep a safety margin around the labeling thresholds so per-timestep
    # noise can never accidentally cross into "both ~0" territory and make
    # a "normal" sequence secretly satisfy the "problem" rule
    seq = []
    for _ in range(SEQUENCE_LENGTH):
        temp = base_temp + rng.normal(0, 0.3)
        hum = base_hum + rng.normal(0, 0.5)
        current = max(0.0, cur_level + rng.normal(0, 0.02))
        voltage = max(0.0, volt_level + rng.normal(0, 0.08))
        if current < CURRENT_EPS and voltage < VOLTAGE_EPS:
            # only allowed when BOTH levels were intentionally near-zero
            # (handled by the branches above); otherwise nudge back up
            if cur_level >= CURRENT_EPS:
                current = CURRENT_EPS + abs(rng.normal(0.05, 0.02))
            if volt_level >= VOLTAGE_EPS:
                voltage = VOLTAGE_EPS + abs(rng.normal(0.3, 0.1))
        seq.append([temp, hum, ldr, current, voltage])
    return seq, 0


def true_label_from_final_reading(row):
    """Ground-truth rule, applied to the LAST reading in a window."""
    temp, hum, ldr, current, voltage = row
    if ldr == 0 and current < CURRENT_EPS and voltage < VOLTAGE_EPS:
        return 1
    return 0


def generate_dataset(n_samples=N_SAMPLES, balance=0.5):
    X, y = [], []
    n_problem = int(n_samples * balance)
    n_normal = n_samples - n_problem

    for _ in range(n_problem):
        seq, label = _make_problem_sequence()
        X.append(seq)
        y.append(label)

    for _ in range(n_normal):
        seq, label = _make_normal_sequence()
        X.append(seq)
        y.append(label)

    X = np.array(X, dtype=np.float32)     # shape (N, SEQUENCE_LENGTH, 5)
    y = np.array(y, dtype=np.float32)     # shape (N,)

    # sanity-check every generated sequence actually matches the rule
    # (applied to its final timestep, which is what the model is really
    # being asked to classify)
    for seq, label in zip(X, y):
        assert true_label_from_final_reading(seq[-1]) == int(label), \
            "generated sequence doesn't match labeling rule"

    # shuffle
    idx = rng.permutation(len(X))
    X, y = X[idx], y[idx]
    return X, y


if __name__ == "__main__":
    X, y = generate_dataset()
    print(f"Dataset shape: X={X.shape}  y={y.shape}")
    print(f"Class balance: {int(y.sum())} problem / {int(len(y) - y.sum())} normal")

    np.savez("synthetic_dataset.npz", X=X, y=y)
    print("Saved synthetic_dataset.npz")

    # also dump a flat CSV of the last timestep of each sequence, for a
    # quick human-readable look at what the data represents
    flat_rows = [list(seq[-1]) + [label] for seq, label in zip(X, y)]
    df = pd.DataFrame(flat_rows, columns=FEATURE_NAMES + ["label"])
    df.to_csv("synthetic_dataset_preview.csv", index=False)
    print("Saved synthetic_dataset_preview.csv (last timestep of each sequence)")
