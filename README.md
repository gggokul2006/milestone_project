# ☀️ AI and Cloud-Enabled Vibration-Assisted Self-Cleaning System for Photovoltaic Panels

An intelligent solar panel monitoring and cleaning system that integrates **IoT, LSTM-based AI prediction, Firebase cloud storage, and vibration-assisted cleaning** to support efficient photovoltaic (PV) panel maintenance.

## 📌 Project Overview

Dust accumulation on photovoltaic panels reduces the amount of sunlight reaching the solar cells, which can affect their power generation efficiency. Traditional cleaning methods often require manual effort, water, and regular maintenance.

To address these challenges, this project proposes an AI and cloud-enabled vibration-assisted self-cleaning system. It uses an ESP32 microcontroller to collect sensor data, an LSTM model to analyse sensor readings and predict cleaning requirements, and servo motors to generate controlled vibrations for dust removal.

Firebase is used for cloud data storage, while a web dashboard supports remote monitoring and performance analysis.

## 🎯 Objectives

- Develop a vibration-assisted mechanism for removing dust from PV panels.
- Monitor solar panel parameters using an ESP32-based IoT system.
- Analyse sensor data using an LSTM-based AI model.
- Store real-time sensor readings and cleaning events in Firebase.
- Evaluate PV panel performance before and after cleaning.
- Reduce dependency on manual cleaning and water-based maintenance.

## ⚙️ System Workflow

1. **Normal Operation:** The PV panel operates under normal environmental conditions.
2. **Sensor Monitoring:** Sensors collect dust-related, voltage, current, temperature, and humidity readings.
3. **ESP32 Data Acquisition:** ESP32 collects the sensor readings and processes the data.
4. **Cloud Storage:** Sensor data is uploaded to Firebase Realtime Database.
5. **AI Prediction:** The LSTM model analyses historical and real-time data to predict the possibility of dust-related performance degradation and cleaning requirements.
6. **Hybrid Decision:** The AI prediction is combined with a safety threshold to determine whether cleaning is required.
7. **Vibration Generation:** If cleaning is required, the ESP32 activates two servo motors to generate controlled oscillations.
8. **Vibration Transmission:** The vibrations are transmitted through a multi-layer structure.
9. **Dust Removal:** The vibration mechanism helps loosen dust particles from the PV panel surface.
10. **Performance Evaluation:** Voltage, current, and power are measured after cleaning and compared with previous readings.
11. **Cloud Logging:** Cleaning events and performance data are stored in Firebase.
12. **Continuous Monitoring:** The system repeats the monitoring and decision-making cycle.

## 🧰 Hardware Requirements

| Component | Purpose |
|---|---|
| ESP32 | Main microcontroller and data acquisition |
| PV Panel | Solar energy generation |
| DHT11 Sensor | Temperature and humidity monitoring |
| LDR | Light intensity-related measurement |
| Voltage Sensor | PV voltage measurement |
| Current Sensor (ACS712) | Current measurement |
| Servo Motors (2) | Controlled vibration generation |
| LCD Display (I2C) | Local parameter display |
| LM2596 Buck Converter | DC voltage regulation |
| Mechanical Layer Structure | Vibration transmission |

## 💻 Software and Technologies

- **Programming:** Embedded C/C++, Python, JavaScript
- **Microcontroller Platform:** Arduino IDE
- **AI / Machine Learning:** Python, TensorFlow / Keras, LSTM
- **Backend:** Flask
- **Cloud Platform:** Firebase Realtime Database
- **Frontend:** HTML, CSS, JavaScript
- **Development Tools:** VS Code, Google Colab / Jupyter Notebook

## 🧠 AI Prediction Model

The project uses a Long Short-Term Memory (LSTM) neural network to analyse sequential sensor readings.

**Model Workflow:**

- Collect sensor readings from the ESP32.
- Store readings in Firebase.
- Prepare historical sensor sequences.
- Apply preprocessing using a trained scaler.
- Pass the sequence to the LSTM model.
- Generate a prediction related to dust-induced performance degradation and cleaning requirements.
- Combine the prediction with a safety threshold before making a cleaning decision.

The model is designed to support intelligent cleaning decisions using time-dependent sensor data.

## ☁️ Cloud Integration

Firebase Realtime Database is used to:

- Store sensor readings in real time.
- Maintain system monitoring data.
- Store cleaning commands and cleaning events.
- Support remote dashboard monitoring.
- Maintain performance records for further analysis.

## 📊 Performance Monitoring

The system measures the PV panel's electrical parameters before and after cleaning.

Electrical power is calculated using:

**P = V × I**

Where:

- P = Electrical Power (Watts)
- V = Voltage (Volts)
- I = Current (Amperes)

The measured values can be compared to evaluate changes in PV output after the cleaning process.

## 🏗️ System Architecture

```text
PV Panel
   |
   v
Sensing Unit
   |
   v
ESP32 Data Acquisition
   |
   v
Firebase Cloud Storage
   |
   v
LSTM AI Prediction
   |
   v
Hybrid Decision
   |
   v
Cleaning Required?
   |
   +---- No ----> Continue Monitoring
   |
   +---- Yes ---> Servo Motor Activation
                       |
                       v
                Vibration Generation
                       |
                       v
                  Dust Removal
                       |
                       v
              Performance Evaluation
                       |
                       v
               Firebase Data Logging
                       |
                       v
                Repeat Monitoring
```

## 🚀 Expected Outcomes

- Real-time monitoring of PV panel parameters.
- AI-assisted prediction of cleaning requirements.
- Vibration-assisted dust removal.
- Cloud-based sensor data and cleaning history.
- Before-and-after PV output comparison.
- Reduced dependency on manual cleaning.

## 🔮 Future Enhancements

- Train and validate the LSTM model using real-world PV sensor datasets.
- Improve dust detection using dedicated dust sensors.
- Optimize vibration frequency and duration.
- Introduce weather-based cleaning prediction.
- Improve energy-efficient cleaning control.
- Extend the prototype for larger solar panel installations.

## ⚠️ Current Prototype Notes

- The current prototype uses an LDR for light-related measurement; it should not be treated as a direct dust measurement without calibration.
- AI prediction performance and actual dust-removal efficiency require real-world experimental validation.
- Before-and-after voltage, current, and power measurements should be calibrated and recorded under comparable environmental conditions.

## 👨‍💻 Project Team

**Project Title:** AI and Cloud-Enabled Vibration-Assisted Self-Cleaning System for Photovoltaic Panels

**Developed by:**
- Gokul G G
- Balaguru R
- Navin S

**Project Guide:** Dr. Antonitta Eileen Pious
