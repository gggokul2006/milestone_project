/*
  SolarFlip Cloud - ESP32 Sensor Hub + Firebase Realtime Database
  ----------------------------------------------------------------
  Hardware retained from the original ZIP:
    DHT11 -> GPIO4
    LDR  -> GPIO12
    ACS712-style current sensor -> GPIO34
    Voltage divider -> GPIO35
    Servo 1 -> GPIO26
    Servo 2 -> GPIO27
    I2C LCD -> 0x27

  Cloud path:
    ESP32 -> Firebase Realtime Database
    Web dashboard -> Firebase Realtime Database
    Cloud AI service -> /predict using the existing LSTM model

  Required Arduino libraries:
    - DHT sensor library by Adafruit
    - Adafruit Unified Sensor
    - LiquidCrystal_I2C
    - ESP32Servo
    - WiFi / WebServer / HTTPClient / WiFiClientSecure are from the ESP32 core

  Firebase setup:
    1. Create a Firebase project + Realtime Database.
    2. Enable Email/Password Authentication.
    3. Create the ESP32 email/password user used below.
    4. Add the Web App and copy its API key.
    5. Put the project database URL below.
    6. Use proper authenticated rules for production.
*/
#include "secrets.h"
#include <WiFi.h>
#include <WebServer.h>
#include <Wire.h>
#include <LiquidCrystal_I2C.h>
#include <DHT.h>
#include <ESP32Servo.h>
#include <HTTPClient.h>
#include <WiFiClientSecure.h>
#include <time.h>

// ---------------------- USER CONFIG ----------------------
const char* WIFI_SSID     = "Project";
const char* WIFI_PASSWORD = "gggokul6";

// Firebase Realtime Database URL, for example:
// https://your-project-default-rtdb.firebaseio.com
const char* FIREBASE_DATABASE_URL = "https://solar-flip-2027-default-rtdb.firebaseio.com/";
const char* FIREBASE_API_KEY      = "AIzaSyCmoxunuaurDA9x56R2XORmaSb29dy_B6w";

const char* FIREBASE_EMAIL = "esp32@solarflip.com";
const char* FIREBASE_PASSWORD = "SolarFlip@12345";

// Email/password Firebase Auth is used by the prototype firmware.
String firebaseIdToken = "";
String firebaseRefreshToken = "";
unsigned long firebaseTokenIssuedAt = 0;
const unsigned long FIREBASE_TOKEN_REFRESH_MS = 50UL * 60UL * 1000UL;

// ---------------------- PIN MAP ----------------------
const int PIN_DHT      = 4;
const int PIN_LDR      = 12;
const int PIN_CURRENT  = 34;
const int PIN_VOLTAGE  = 35;

const int PIN_SERVO1 = 26;
const int PIN_SERVO2 = 27;

#define DHTTYPE DHT11
DHT dht(PIN_DHT, DHTTYPE);

// ---------------------- CALIBRATION ----------------------
const float ADC_VREF   = 3.3;       // ESP32 ADC reference assumption
const float ADC_MAXVAL = 4095.0;
const float VOLTAGE_DIVIDER_RATIO = 5.0;

const float CURRENT_SENSITIVITY_V_PER_A = 0.100;
const float CURRENT_ZERO_VOLTAGE = 1.65;

// ---------------------- SERVO CONFIG ----------------------
const int SERVO1_IDLE_ANGLE = 0;
const int SERVO1_FLIP_ANGLE = 7;
const int SERVO2_IDLE_ANGLE = 7;
const int SERVO2_FLIP_ANGLE = 0;

const unsigned long SERVO_TOTAL_RUN_MS     = 15000;
const unsigned long SERVO_FLIP_INTERVAL_MS = 200;

Servo servo1;
Servo servo2;
bool servoRoutineActive = false;

// ---------------------- TIMING ----------------------
const unsigned long SENSOR_READ_INTERVAL_MS = 2000;
const unsigned long LCD_CYCLE_MS            = 2000;
const unsigned long CLOUD_POLL_INTERVAL_MS  = 2000;

LiquidCrystal_I2C lcd(0x27, 16, 2);
WebServer server(80);

struct SensorReadings {
  float temperatureC = NAN;
  float humidity     = NAN;
  int   ldrRaw       = 0;
  float current      = 0;
  float voltage      = 0;
} readings;

SensorReadings beforeCleaning;
unsigned long lastSensorRead = 0;
unsigned long lastLcdSwitch  = 0;
unsigned long lastCloudPoll  = 0;
int lcdScreen = 0;

// ---------------------- HELPERS ----------------------

String firebaseBaseUrl() {
  String base = FIREBASE_DATABASE_URL;
  if (base.endsWith("/")) base.remove(base.length() - 1);
  return base;
}

String jsonEscape(const String& input) {
  String out = input;
  out.replace("\\", "\\\\");
  out.replace("\"", "\\\"");
  return out;
}

String extractJsonString(const String& json, const String& key) {
  String marker = "\"" + key + "\":\"";
  int start = json.indexOf(marker);
  if (start < 0) return "";
  start += marker.length();
  int end = json.indexOf("\"", start);
  if (end < 0) return "";
  return json.substring(start, end);
}

bool firebaseRequest(
  const String& method,
  const String& path,
  const String& body,
  String& response,
  int& statusCode
) {
 if (WiFi.status() != WL_CONNECTED) {
  return false;
}

  WiFiClientSecure client;
  client.setInsecure(); // Prototype convenience; use certificate validation in production.

  HTTPClient http;
  String url = firebaseBaseUrl() + path + ".json";

  if (!http.begin(client, url)) return false;

  http.addHeader("Content-Type", "application/json");
  if (method == "GET") {
    statusCode = http.GET();
  } else if (method == "PUT") {
    statusCode = http.PUT(body);
  } else if (method == "POST") {
    statusCode = http.POST(body);
  } else if (method == "PATCH") {
    statusCode = http.sendRequest("PATCH", body);
  } else {
    http.end();
    return false;
  }

  response = http.getString();
  http.end();
  return true;
}

// ---------------------- Firebase Authentication ----------------------
bool firebaseEmailPasswordSignIn() {
  if (WiFi.status() != WL_CONNECTED) return false;

  WiFiClientSecure client;
  client.setInsecure();

  HTTPClient http;
  String url = String("https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key=") + FIREBASE_API_KEY;

  if (!http.begin(client, url)) return false;
  http.addHeader("Content-Type", "application/json");

  String body = "{\"email\":\"" + jsonEscape(FIREBASE_EMAIL) +
                "\",\"password\":\"" + jsonEscape(FIREBASE_PASSWORD) +
                "\",\"returnSecureToken\":true}";

  int code = http.POST(body);
  String response = http.getString();
  http.end();

  if (code < 200 || code >= 300) {
    Serial.print("Firebase email/password auth failed: ");
    Serial.println(code);
    Serial.println(response);
    return false;
  }

  firebaseIdToken = extractJsonString(response, "idToken");
  firebaseRefreshToken = extractJsonString(response, "refreshToken");
  firebaseTokenIssuedAt = millis();

  Serial.println("Firebase email/password authentication OK");
  return firebaseIdToken.length() > 0;
}

bool firebaseRefreshIdToken() {
  if (firebaseRefreshToken.length() == 0) {
    return firebaseEmailPasswordSignIn();
  }

  WiFiClientSecure client;
  client.setInsecure();

  HTTPClient http;
  String url = String("https://securetoken.googleapis.com/v1/token?key=") + FIREBASE_API_KEY;

  if (!http.begin(client, url)) return false;
  http.addHeader("Content-Type", "application/x-www-form-urlencoded");

  String body = "grant_type=refresh_token&refresh_token=" + firebaseRefreshToken;
  int code = http.POST(body);
  String response = http.getString();
  http.end();

  if (code < 200 || code >= 300) {
    firebaseIdToken = "";
    firebaseRefreshToken = "";
    Serial.print("Firebase token refresh failed: ");
    Serial.println(code);
    Serial.println(response);
    return firebaseEmailPasswordSignIn();
  }

  String newToken = extractJsonString(response, "id_token");
  String newRefresh = extractJsonString(response, "refresh_token");

  if (newToken.length() == 0) {
    firebaseIdToken = "";
    firebaseRefreshToken = "";
    return firebaseEmailPasswordSignIn();
  }

  firebaseIdToken = newToken;
  if (newRefresh.length() > 0) firebaseRefreshToken = newRefresh;
  firebaseTokenIssuedAt = millis();
  return true;
}

bool ensureFirebaseAuth() {
  if (firebaseIdToken.length() == 0) return firebaseEmailPasswordSignIn();

  if (millis() - firebaseTokenIssuedAt >= FIREBASE_TOKEN_REFRESH_MS) {
    return firebaseRefreshIdToken();
  }

  return true;
}

bool syncNtpTime() {
  configTime(0, 0, "pool.ntp.org", "time.nist.gov");

  Serial.println("Syncing ESP32 clock with NTP...");

  for (int i = 0; i < 30; i++) {
    time_t now = time(nullptr);

    if (now > 1000000000UL) {
      Serial.print("NTP time synced: ");
      Serial.println(now);
      return true;
    }

    delay(1000);
  }

  Serial.println("NTP sync failed. Timestamp will remain invalid.");
  return false;
}

unsigned long long validTimestampMs() {
  time_t now = time(nullptr);

  if (now <= 1000000000UL) {
    return 0;
  }

  return (unsigned long long)now * 1000ULL;
}

// ---------------- Sensor helpers ----------------

void readSensors() {
  float t = dht.readTemperature();
  float h = dht.readHumidity();

  if (!isnan(t)) readings.temperatureC = t;
  if (!isnan(h)) readings.humidity = h;

  readings.ldrRaw = digitalRead(PIN_LDR);

  int rawVoltage = analogRead(PIN_VOLTAGE);
  float vAdcVoltage = (rawVoltage / ADC_MAXVAL) * ADC_VREF;
  readings.voltage = vAdcVoltage * VOLTAGE_DIVIDER_RATIO;

  int rawCurrent = analogRead(PIN_CURRENT);
  float vAdcCurrent = (rawCurrent / ADC_MAXVAL) * ADC_VREF;
  readings.current = (vAdcCurrent - CURRENT_ZERO_VOLTAGE) /
                     CURRENT_SENSITIVITY_V_PER_A;

  if (readings.current < 0) readings.current = 0;

  // Keep the values realistic for the dashboard/model.
  if (readings.voltage < 0) readings.voltage = 0;
}

float currentPower() {
  return readings.voltage * readings.current;
}

String readingJson() {
  String json = "{";
  json += "\"timestamp\":" + String(validTimestampMs()) + ",";
  json += "\"temperature_c\":" + (isnan(readings.temperatureC) ? String("null") : String(readings.temperatureC, 2)) + ",";
  json += "\"humidity_pct\":" + (isnan(readings.humidity) ? String("null") : String(readings.humidity, 2)) + ",";
  json += "\"ldr_raw\":" + String(readings.ldrRaw) + ",";
  json += "\"current_a\":" + String(readings.current, 3) + ",";
  json += "\"voltage_v\":" + String(readings.voltage, 3) + ",";
  json += "\"power_w\":" + String(currentPower(), 3) + ",";
  json += "\"servo_active\":" + String(servoRoutineActive ? "true" : "false");
  json += "}";
  return json;
}

// ---------------- Cloud data ----------------

bool uploadSensorReading() {
  if (WiFi.status() != WL_CONNECTED) return false;

  String response;
  int code = 0;
  String key = String((unsigned long long)time(nullptr) * 1000ULL + millis() % 1000);
  String path = "/solar_panel/sensor_readings/" + key;

  if (!firebaseRequest("PUT", path, readingJson(), response, code)) return false;

  if (code == 401) {
    firebaseIdToken = "";
    if (!firebaseEmailPasswordSignIn()) return false;
    if (!firebaseRequest("PUT", path, readingJson(), response, code)) return false;
  }
  if (code < 200 || code >= 300) {
    Serial.print("Firebase sensor upload failed: ");
    Serial.println(code);
    Serial.println(response);
    return false;
  }

  Serial.print("Firebase sensor upload OK: ");
  Serial.println(code);
  return true;
}

bool cloudCleaningRequested() {

  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("CLOUD COMMAND: WiFi not connected");
    return false;
  }

  Serial.println("CLOUD COMMAND: Checking...");

  String response;
  int code = 0;

  if (!firebaseRequest(
        "GET",
        "/solar_panel/commands/clean",
        "",
        response,
        code
      )) {
    Serial.println("CLOUD COMMAND: Firebase request failed");
    return false;
  }

  Serial.print("CLOUD COMMAND HTTP CODE: ");
  Serial.println(code);

  Serial.print("CLOUD COMMAND RESPONSE: ");
  Serial.println(response);

  if (code == 401) {

    Serial.println("CLOUD COMMAND: Token expired. Re-authenticating...");

    firebaseIdToken = "";

    if (!firebaseEmailPasswordSignIn()) {
      Serial.println("CLOUD COMMAND: Re-authentication failed");
      return false;
    }

    if (!firebaseRequest(
          "GET",
          "/solar_panel/commands/clean",
          "",
          response,
          code
        )) {
      Serial.println("CLOUD COMMAND: Retry request failed");
      return false;
    }

    Serial.print("CLOUD COMMAND RETRY CODE: ");
    Serial.println(code);

    Serial.print("CLOUD COMMAND RETRY RESPONSE: ");
    Serial.println(response);
  }

  if (code < 200 || code >= 300) {
    Serial.println("CLOUD COMMAND: HTTP error");
    return false;
  }

  if (response.indexOf("\"requested\":true") >= 0) {
    Serial.println("CLOUD COMMAND REQUESTED: TRUE");
    return true;
  }

  Serial.println("CLOUD COMMAND REQUESTED: FALSE");
  return false;
}

void clearCloudCleaningCommand() {
  if (!ensureFirebaseAuth()) return;
  String response;
  int code = 0;
  firebaseRequest(
    "PUT",
    "/solar_panel/commands/clean",
    "{\"requested\":false,\"timestamp\":" + String(validTimestampMs()) + "}",
    response,
    code
  );
}

void uploadCleaningEvent(
  const String& trigger,
  float beforePower,
  float afterPower,
  int beforeLdr,
  int afterLdr
) {

  Serial.println("CLEANING EVENT: Starting upload...");

  float powerImprovement = 0;

  if (beforePower != 0) {
    powerImprovement =
      ((afterPower - beforePower) / beforePower) * 100.0;
  }

  String body = "{";
  body += "\"timestamp\":" +
          String(validTimestampMs()) + ",";
  body += "\"trigger\":\"" +
          jsonEscape(trigger) + "\",";
  body += "\"before_power\":" +
          String(beforePower, 3) + ",";
  body += "\"after_power\":" +
          String(afterPower, 3) + ",";
  body += "\"before_ldr\":" +
          String(beforeLdr) + ",";
  body += "\"after_ldr\":" +
          String(afterLdr) + ",";
  body += "\"power_improvement_pct\":" +
          String(powerImprovement, 2) + ",";
  body += "\"status\":\"COMPLETED\"";
  body += "}";

  Serial.println("CLEANING EVENT BODY:");
  Serial.println(body);

  String response;
  int code = 0;

  bool success = firebaseRequest(
    "POST",
    "/solar_panel/cleaning_events",
    body,
    response,
    code
  );

  if (!success) {
    Serial.println("CLEANING EVENT: Firebase request FAILED");
    return;
  }

  Serial.print("Cleaning event upload HTTP: ");
  Serial.println(code);

  Serial.print("Cleaning event response: ");
  Serial.println(response);

  if (code >= 200 && code < 300) {
    Serial.println("CLEANING EVENT UPLOAD SUCCESS");
  } else {
    Serial.println("CLEANING EVENT UPLOAD FAILED");
  }
}

// ---------------- Servo routine ----------------
void runServoTriggerRoutine(const String& trigger) {

  Serial.println("================================");
  Serial.println("CLEANING ROUTINE STARTED");
  Serial.print("Trigger: ");
  Serial.println(trigger);

  readSensors();

  float beforePower = currentPower();
  int beforeLdr = readings.ldrRaw;

  Serial.print("BEFORE LDR: ");
  Serial.println(beforeLdr);

  Serial.print("BEFORE POWER: ");
  Serial.println(beforePower);

  servoRoutineActive = true;

  lcd.clear();
  lcd.setCursor(0, 0);
  lcd.print("Servo trigger!");
  lcd.setCursor(0, 1);
  lcd.print("Running 15s...");

  Serial.println("SERVO CLEANING STARTED");

  unsigned long start = millis();
  bool atFlip = false;
while (millis() - start < SERVO_TOTAL_RUN_MS) {

  atFlip = !atFlip;

  Serial.print("Servo step: ");
  Serial.println(atFlip ? "FLIP" : "IDLE");

  servo1.write(
    atFlip ? SERVO1_FLIP_ANGLE : SERVO1_IDLE_ANGLE
  );

  servo2.write(
    atFlip ? SERVO2_FLIP_ANGLE : SERVO2_IDLE_ANGLE
  );

  delay(SERVO_FLIP_INTERVAL_MS);
}

Serial.println("15 SECONDS COMPLETED");

  servo1.write(SERVO1_IDLE_ANGLE);
  servo2.write(SERVO2_IDLE_ANGLE);

  servoRoutineActive = false;

  Serial.println("SERVO CLEANING COMPLETED");

  delay(500);

  readSensors();

  float afterPower = currentPower();
  int afterLdr = readings.ldrRaw;

  Serial.print("AFTER LDR: ");
  Serial.println(afterLdr);

  Serial.print("AFTER POWER: ");
  Serial.println(afterPower);

  Serial.println("Uploading cleaning event...");

  uploadCleaningEvent(
    trigger,
    beforePower,
    afterPower,
    beforeLdr,
    afterLdr
  );

  uploadSensorReading();

  Serial.println("CLEANING ROUTINE FINISHED");
  Serial.println("================================");
}

// ---------------- LCD ----------------

void updateLCD() {
  if (servoRoutineActive) return;
  if (millis() - lastLcdSwitch < LCD_CYCLE_MS) return;
  lastLcdSwitch = millis();
  lcdScreen = (lcdScreen + 1) % 4;

  lcd.clear();
  switch (lcdScreen) {
    case 0:
      lcd.setCursor(0, 0);
      lcd.print("Temp:");
      if (isnan(readings.temperatureC)) lcd.print("ERR");
      else { lcd.print(readings.temperatureC, 1); lcd.print((char)223); lcd.print("C"); }
      lcd.setCursor(0, 1);
      lcd.print("Hum:");
      if (isnan(readings.humidity)) lcd.print("ERR");
      else { lcd.print(readings.humidity, 1); lcd.print("%"); }
      break;

    case 1:
      lcd.setCursor(0, 0);
      lcd.print("I:");
      lcd.print(readings.current, 2);
      lcd.print("A");
      lcd.setCursor(0, 1);
      lcd.print("V:");
      lcd.print(readings.voltage, 2);
      lcd.print("V");
      break;

    case 2:
      lcd.setCursor(0, 0);
      lcd.print("LDR:");
      lcd.print(readings.ldrRaw);
      lcd.setCursor(0, 1);
      lcd.print("P:");
      lcd.print(currentPower(), 1);
      lcd.print("W");
      break;

    case 3:
      lcd.setCursor(0, 0);
      lcd.print("Cloud:");
      lcd.setCursor(0, 1);
      lcd.print(firebaseIdToken.length() ? "CONNECTED" : "OFFLINE");
      break;
  }
}

// ---------------- Local Web server handlers ----------------

void handleRoot() {
  String msg = "SolarFlip Cloud ESP32\n\n";
  msg += "GET /status  -> JSON sensor readings\n";
  msg += "GET /1       -> trigger 15s servo cleaning\n";
  msg += "Firebase    -> cloud sensor/history/event storage\n";
  server.send(200, "text/plain", msg);
}

void handleStatus() {
  readSensors();
  server.send(200, "application/json", readingJson());
}

void handleTrigger() {
  if (servoRoutineActive) {
    server.send(409, "text/plain", "Servo routine already running");
    return;
  }

  server.send(200, "text/plain", "Servo trigger started (15s oscillation)");
  runServoTriggerRoutine("LOCAL_HTTP");
}

// ---------------- Setup / Loop ----------------

void setup() {
  Serial.begin(115200);

  analogReadResolution(12);
  dht.begin();

  pinMode(PIN_LDR, INPUT);

  ESP32PWM::allocateTimer(0);
  ESP32PWM::allocateTimer(1);
  servo1.setPeriodHertz(50);
  servo2.setPeriodHertz(50);
  servo1.attach(PIN_SERVO1, 500, 2400);
  servo2.attach(PIN_SERVO2, 500, 2400);
  servo1.write(SERVO1_IDLE_ANGLE);
  servo2.write(SERVO2_IDLE_ANGLE);

  lcd.begin(16, 2);
  lcd.backlight();
  lcd.setCursor(0, 0);
  lcd.print("Connecting WiFi");

  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  unsigned long startAttempt = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - startAttempt < 20000) {
    delay(300);
    Serial.print(".");
  }

  lcd.clear();

  if (WiFi.status() == WL_CONNECTED) {
    Serial.println();
    Serial.print("Connected. IP: ");
    Serial.println(WiFi.localIP());

    lcd.setCursor(0, 0);
    lcd.print("WiFi OK");
    lcd.setCursor(0, 1);
    lcd.print(WiFi.localIP());

    syncNtpTime();
    delay(1200);

    firebaseEmailPasswordSignIn();
  } else {
    Serial.println("WiFi failed");
    lcd.setCursor(0, 0);
    lcd.print("WiFi FAILED");
  }

  delay(1200);

  server.on("/", handleRoot);
  server.on("/status", handleStatus);
  server.on("/1", handleTrigger);
  server.begin();

  Serial.println("HTTP server started");
}

void loop() {
  server.handleClient();

  if (!servoRoutineActive && millis() - lastSensorRead >= SENSOR_READ_INTERVAL_MS) {
    lastSensorRead = millis();
    readSensors();

    Serial.print("T="); Serial.print(readings.temperatureC);
    Serial.print(" H="); Serial.print(readings.humidity);
    Serial.print(" LDR="); Serial.print(readings.ldrRaw);
    Serial.print(" I="); Serial.print(readings.current);
    Serial.print(" V="); Serial.print(readings.voltage);
    Serial.print(" P="); Serial.println(currentPower());

    uploadSensorReading();
  }

  if (!servoRoutineActive && millis() - lastCloudPoll >= CLOUD_POLL_INTERVAL_MS) {
    lastCloudPoll = millis();

    if (cloudCleaningRequested()) {
      clearCloudCleaningCommand();
      runServoTriggerRoutine("CLOUD_AI_OR_WEB");
    }
  }

  updateLCD();
}
