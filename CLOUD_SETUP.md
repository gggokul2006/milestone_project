# SolarFlip Cloud — cloud implementation

This folder upgrades the original desktop-only project into the architecture described by the conference paper:

ESP32 sensors → Firebase Realtime Database → Cloud LSTM → Web Dashboard → cloud cleaning command → ESP32 servos.

## What was added

- `cloud_dashboard/` — responsive cloud web dashboard.
- Firebase Realtime Database integration for:
  - `sensor_readings`
  - `ai_predictions`
  - `cleaning_events`
  - `commands/clean`
- `cloud_ai/` — Flask API that loads the existing `lstm_fault_model.keras` and `scaler.pkl`.
- `firebase.json` and `database.rules.json` for Firebase Hosting/RTDB.
- ESP32 firmware updated to upload sensor readings and receive a cloud cleaning command.

## Firebase setup

1. Create a Firebase project.
2. Create a Realtime Database.
3. For prototype testing, the included rules allow read/write under `solar_panel`. Do not use those public rules for a production deployment; replace them with authenticated rules.
4. Add a Web App in Firebase and copy its config into:
   `cloud_dashboard/firebase-config.js`
5. Copy the Realtime Database URL into the same config.
6. Deploy hosting from the project root:
   `firebase login`
   `firebase init`
   `firebase deploy`

## Cloud AI setup

The backend is in `cloud_ai/`.

Local test:
```bash
cd cloud_ai
pip install -r requirements.txt
python app.py
```

Then set `CLOUD_AI_URL` in `cloud_dashboard/firebase-config.js`.

For Render, the included `render.yaml` can be used as the deployment blueprint. The deployed service must expose:
`POST /predict`

## ESP32 Firebase configuration

Open `solar_flip_2027.ino` and fill:
- `FIREBASE_DATABASE_URL`
- `FIREBASE_API_KEY`

The firmware uses Firebase Authentication's anonymous sign-in REST endpoint and Firebase Realtime Database REST writes. The first upload creates the database path automatically.

## Cloud data model

```text
solar_panel/
  sensor_readings/
    <push-id>/
      timestamp
      temperature_c
      humidity_pct
      ldr_raw
      current_a
      voltage_v
      power_w
      servo_active

  ai_predictions/
    <push-id>/
      timestamp
      probability
      status

  cleaning_events/
    <push-id>/
      timestamp
      trigger
      before_power
      after_power
      before_ldr
      after_ldr
      status

  commands/
    clean/
      requested
      timestamp
```

## Important hardware note

The original ZIP uses a digital LDR, not the paper's analog dust sensor. The dashboard therefore labels this field `Dust / LDR` instead of pretending it is a calibrated dust concentration.

The existing LSTM model from the ZIP is retained and served by `cloud_ai/app.py`.

## Paper alignment

The conference paper describes cloud storage for sensor readings, AI predictions and cleaning events, plus a web dashboard showing status, trends, AI status, cleaning status and historical performance. The implementation here follows that structure while keeping the original ESP32/LDR hardware intact.
