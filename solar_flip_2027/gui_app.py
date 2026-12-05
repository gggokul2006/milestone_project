

import pickle
import queue
import threading
import time
from collections import deque
from datetime import datetime

import numpy as np
import requests
import customtkinter as ctk

from tensorflow import keras

# ---------------------- CONFIG ----------------------
MODEL_PATH = "lstm_fault_model.keras"
SCALER_PATH = "scaler.pkl"

POLL_INTERVAL_SEC = 2.0          # how often to hit /status
TRIGGER_COOLDOWN_SEC = 20.0      # min seconds between /1 calls
REQUEST_TIMEOUT_SEC = 4.0
PROBLEM_THRESHOLD = 0.5

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")


# ---------------------- Model wrapper ----------------------
class FaultPredictor:
    def __init__(self, model_path, scaler_path):
        self.model = keras.models.load_model(model_path)
        with open(scaler_path, "rb") as f:
            data = pickle.load(f)
        self.scaler = data["scaler"]
        self.sequence_length = data["sequence_length"]
        self.feature_names = data["feature_names"]
        self.buffer = deque(maxlen=self.sequence_length)

    def push_reading(self, temp, hum, ldr, current, voltage):
        self.buffer.append([temp, hum, ldr, current, voltage])

    def ready(self):
        return len(self.buffer) == self.sequence_length

    def predict(self):
        if not self.ready():
            return None
        X = np.array(self.buffer, dtype=np.float32).reshape(
            1, self.sequence_length, len(self.feature_names)
        )
        shape = X.shape
        X_scaled = self.scaler.transform(X.reshape(-1, shape[-1])).reshape(shape)
        prob = float(self.model.predict(X_scaled, verbose=0).ravel()[0])
        return prob


# ---------------------- Background polling worker ----------------------
class PollerThread(threading.Thread):
    def __init__(self, ip, predictor, out_queue, stop_event):
        super().__init__(daemon=True)
        # IP is captured once as a plain string at construction time.
        # Tkinter widgets must not be touched from a background thread,
        # so we never read self.ip_entry from here.
        self.ip = ip.strip()
        self.predictor = predictor
        self.out_queue = out_queue
        self.stop_event = stop_event
        self.last_trigger_time = 0.0

    def run(self):
        ip = self.ip
        while not self.stop_event.is_set():
            if not ip:
                time.sleep(POLL_INTERVAL_SEC)
                continue

            try:
                resp = requests.get(f"http://{ip}/status", timeout=REQUEST_TIMEOUT_SEC)
                resp.raise_for_status()
                data = resp.json()

                temp = data.get("temperature_c")
                hum = data.get("humidity_pct")
                ldr = data.get("ldr_raw")
                current = data.get("current_a")
                voltage = data.get("voltage_v")

                if None in (temp, hum, ldr, current, voltage):
                    self.out_queue.put(("error", "Incomplete /status payload"))
                else:
                    self.predictor.push_reading(temp, hum, ldr, current, voltage)
                    prob = self.predictor.predict()

                    self.out_queue.put(("reading", {
                        "temp": temp, "hum": hum, "ldr": ldr,
                        "current": current, "voltage": voltage,
                        "prob": prob,
                    }))

                    if prob is not None and prob >= PROBLEM_THRESHOLD:
                        now = time.time()
                        if now - self.last_trigger_time >= TRIGGER_COOLDOWN_SEC:
                            self.last_trigger_time = now
                            self._fire_trigger(ip, prob)

            except requests.exceptions.RequestException as e:
                self.out_queue.put(("error", f"Connection error: {e}"))

            time.sleep(POLL_INTERVAL_SEC)

    def _fire_trigger(self, ip, prob):
        def do_trigger():
            try:
                r = requests.get(f"http://{ip}/1", timeout=REQUEST_TIMEOUT_SEC + 2)
                self.out_queue.put(("trigger", f"Sent /1 (prob={prob:.2f}) -> HTTP {r.status_code}"))
            except requests.exceptions.RequestException as e:
                self.out_queue.put(("error", f"Trigger call failed: {e}"))
        threading.Thread(target=do_trigger, daemon=True).start()


# ---------------------- GUI ----------------------
class DashboardApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("ESP32 Sensor Hub — LSTM Fault Monitor")
        self.geometry("880x640")
        self.minsize(760, 560)

        self.out_queue = queue.Queue()
        self.stop_event = threading.Event()
        self.poller = None
        self.predictor = None

        self._build_layout()
        self._load_model_async()

        self.after(150, self._process_queue)

    # ---------- layout ----------
    def _build_layout(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        # --- Top bar: IP entry + controls ---
        top = ctk.CTkFrame(self, corner_radius=12)
        top.grid(row=0, column=0, sticky="ew", padx=16, pady=(16, 8))
        top.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(top, text="ESP32 IP:", font=ctk.CTkFont(size=14, weight="bold")).grid(
            row=0, column=0, padx=(16, 8), pady=14)
        self.ip_entry = ctk.CTkEntry(top, placeholder_text="e.g. 192.168.1.50")
        self.ip_entry.grid(row=0, column=1, sticky="ew", pady=14)

        self.start_btn = ctk.CTkButton(top, text="Start Monitoring", command=self.start_monitoring)
        self.start_btn.grid(row=0, column=2, padx=8, pady=14)
        self.stop_btn = ctk.CTkButton(top, text="Stop", fg_color="#8a2c2c",
                                       hover_color="#6e2323", command=self.stop_monitoring,
                                       state="disabled")
        self.stop_btn.grid(row=0, column=3, padx=(0, 16), pady=14)

        self.status_label = ctk.CTkLabel(top, text="Model: loading...", text_color="gray70")
        self.status_label.grid(row=1, column=0, columnspan=4, sticky="w", padx=16, pady=(0, 10))

        # --- Middle: sensor cards + prediction panel ---
        mid = ctk.CTkFrame(self, fg_color="transparent")
        mid.grid(row=1, column=0, sticky="ew", padx=16, pady=8)
        mid.grid_columnconfigure((0, 1, 2), weight=1)

        self.card_vars = {}
        cards = [
            ("temp", "Temperature", "°C"),
            ("hum", "Humidity", "%"),
            ("ldr", "LDR (digital)", ""),
            ("current", "Current", "A"),
            ("voltage", "Voltage", "V"),
        ]
        cards_frame = ctk.CTkFrame(mid, corner_radius=12)
        cards_frame.grid(row=0, column=0, columnspan=2, sticky="nsew", padx=(0, 8))
        for i, (key, label, unit) in enumerate(cards):
            cards_frame.grid_columnconfigure(i % 3, weight=1)
            cell = ctk.CTkFrame(cards_frame, corner_radius=10, fg_color="#20242c")
            cell.grid(row=i // 3, column=i % 3, padx=10, pady=10, sticky="nsew")
            ctk.CTkLabel(cell, text=label, font=ctk.CTkFont(size=12), text_color="gray70").pack(
                padx=14, pady=(10, 0))
            val_lbl = ctk.CTkLabel(cell, text="--", font=ctk.CTkFont(size=22, weight="bold"))
            val_lbl.pack(padx=14, pady=(0, 10))
            self.card_vars[key] = (val_lbl, unit)

        # prediction panel
        pred_frame = ctk.CTkFrame(mid, corner_radius=12, fg_color="#20242c")
        pred_frame.grid(row=0, column=2, sticky="nsew", padx=(8, 0))
        ctk.CTkLabel(pred_frame, text="LSTM PREDICTION", font=ctk.CTkFont(size=12), text_color="gray70").pack(
            pady=(16, 4))
        self.pred_indicator = ctk.CTkLabel(pred_frame, text="—", font=ctk.CTkFont(size=26, weight="bold"),
                                            fg_color="#333", corner_radius=10, width=160, height=60)
        self.pred_indicator.pack(pady=8)
        self.pred_prob_label = ctk.CTkLabel(pred_frame, text="probability: --", font=ctk.CTkFont(size=13))
        self.pred_prob_label.pack(pady=(0, 16))

        # --- Bottom: log console ---
        log_frame = ctk.CTkFrame(self, corner_radius=12)
        log_frame.grid(row=2, column=0, sticky="nsew", padx=16, pady=(8, 16))
        log_frame.grid_rowconfigure(1, weight=1)
        log_frame.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(log_frame, text="Event Log", font=ctk.CTkFont(size=13, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=14, pady=(10, 0))
        self.log_box = ctk.CTkTextbox(log_frame, font=ctk.CTkFont(family="Consolas", size=12))
        self.log_box.grid(row=1, column=0, sticky="nsew", padx=14, pady=10)
        self.log_box.configure(state="disabled")

    # ---------- model loading ----------
    def _load_model_async(self):
        def load():
            try:
                self.predictor = FaultPredictor(MODEL_PATH, SCALER_PATH)
                self.out_queue.put(("status", "Model loaded. Enter ESP32 IP and click Start."))
            except Exception as e:
                self.out_queue.put(("error", f"Failed to load model: {e}"))
        threading.Thread(target=load, daemon=True).start()

    # ---------- controls ----------
    def start_monitoring(self):
        if self.predictor is None:
            self._log("Model not loaded yet, please wait...")
            return
        ip = self.ip_entry.get().strip()
        if not ip:
            self._log("Enter the ESP32 IP address first.")
            return

        self.stop_event.clear()
        self.poller = PollerThread(
            ip=ip,
            predictor=self.predictor,
            out_queue=self.out_queue,
            stop_event=self.stop_event,
        )
        self.poller.start()
        self.start_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self._log(f"Started monitoring {ip}")

    def stop_monitoring(self):
        self.stop_event.set()
        self.start_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")
        self._log("Stopped monitoring.")

    # ---------- queue processing (runs on main/UI thread) ----------
    def _process_queue(self):
        try:
            while True:
                kind, payload = self.out_queue.get_nowait()
                if kind == "reading":
                    self._update_readings(payload)
                elif kind == "status":
                    self.status_label.configure(text=payload)
                elif kind == "trigger":
                    self._log(f"[TRIGGER] {payload}")
                elif kind == "error":
                    self._log(f"[ERROR] {payload}")
        except queue.Empty:
            pass
        self.after(150, self._process_queue)

    def _update_readings(self, r):
        self.card_vars["temp"][0].configure(text=f'{r["temp"]:.1f}')
        self.card_vars["hum"][0].configure(text=f'{r["hum"]:.1f}')
        self.card_vars["ldr"][0].configure(text=f'{int(r["ldr"])}')
        self.card_vars["current"][0].configure(text=f'{r["current"]:.2f}')
        self.card_vars["voltage"][0].configure(text=f'{r["voltage"]:.2f}')

        prob = r["prob"]
        if prob is None:
            self.pred_indicator.configure(text="warming up...", fg_color="#444")
            self.pred_prob_label.configure(text="collecting window...")
        else:
            is_problem = prob >= PROBLEM_THRESHOLD
            self.pred_indicator.configure(
                text="PROBLEM" if is_problem else "OK",
                fg_color="#8a2c2c" if is_problem else "#2c8a4a",
            )
            self.pred_prob_label.configure(text=f"probability: {prob*100:.1f}%")

    def _log(self, msg):
        ts = datetime.now().strftime("%H:%M:%S")
        self.log_box.configure(state="normal")
        self.log_box.insert("end", f"[{ts}] {msg}\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")


if __name__ == "__main__":
    app = DashboardApp()
    app.mainloop()
