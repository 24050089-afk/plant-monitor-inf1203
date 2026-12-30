#include <Arduino.h>
#include <Wire.h>
#include <esp_arduino_version.h>
#include "oled_hmi.h"
#include "wireless.h"
#include "uart_watchdog.h"

// Dedicated Plant Monitor firmware for ESP32-S3 + CH343.
constexpr uint8_t SDA_PIN = 8, SCL_PIN = 9, BOOT_BUTTON_GPIO = 0;
constexpr uint8_t FAN_EN = 17, FAN_IN1 = 16, FAN_IN2 = 15;
constexpr uint8_t PUMP_EN = 4, PUMP_IN3 = 6, PUMP_IN4 = 5;
// L298N #2 channel A uses OUT1/OUT2. GPIO8/9 remain reserved for I2C.
constexpr uint8_t NUTRIENT_ENA = 12, NUTRIENT_IN1 = 10, NUTRIENT_IN2 = 11;
constexpr uint8_t MOTOR_PUMP = 0, MOTOR_FAN = 1, MOTOR_NUTRIENT = 2;
constexpr uint8_t enables[] = {PUMP_EN, FAN_EN, NUTRIENT_ENA};
constexpr uint8_t forwardPins[] = {PUMP_IN3, FAN_IN1, NUTRIENT_IN1};
constexpr uint8_t reversePins[] = {PUMP_IN4, FAN_IN2, NUTRIENT_IN2};
constexpr const char *motorNames[] = {"pump", "fan", "nutrient"};
constexpr uint8_t channels[] = {1, 0, 2};
constexpr uint8_t motorCount = sizeof(enables) / sizeof(enables[0]);
bool pwmReady[motorCount] = {};
uint8_t soilPin = 7;
bool streaming = false, bootWasLow = false;
unsigned long lastSample = 0, motorStartedAt = 0;
bool motorRunning = false, nutrientRunning = false;
String commandBuffer;
bool discardLine = false;
UartWatchdog uartWatchdog;
bool dosed = false;
unsigned long lastNutrientStart = 0;
String hmiStage = "UNKNOWN", hmiMode = "MANUAL", hmiMotor = "OFF";
uint8_t hmiAlerts = 0;
unsigned long lastHmi = 0;
float lastTemperature = NAN, lastHumidity = NAN, lastLux = NAN;
int lastSoil = -1;

String shown(float value, uint8_t decimals) {
  return isfinite(value) ? String(value, static_cast<unsigned int>(decimals)) : String("--");
}
void showHmi() {
  if (!Hmi::present) return;
  Hmi::clear();
  Hmi::text(0, !Link::enabled ? "PLANT MONITOR  UART" : Link::online ? "PLANT MONITOR  WIFI" : WiFi.status()==WL_CONNECTED ? "WIFI OK   WAIT PC" : "WIFI CONNECTING");
  Hmi::text(1, "TEMP " + shown(lastTemperature, 1) + "C");
  Hmi::text(2, "HUM  " + shown(lastHumidity, 0) + "%");
  Hmi::text(3, "LUX  " + shown(lastLux, 0));
  Hmi::text(4, String(soilPin == 7 ? "M1 " : "M2 ") + "SOIL " + (lastSoil < 0 ? String("--") : String(lastSoil)) + " ADC");
  Hmi::text(5, "MODE " + hmiMode + "  " + hmiMotor);
  if (lastHmi && millis() - lastHmi < 10000) {
    Hmi::text(6, "STAGE " + hmiStage);
    Hmi::text(7, "ALERT " + String(hmiAlerts) + "  PC OK");
  } else {
    Hmi::text(6, "STAGE UNKNOWN");
    Hmi::text(7, "PC OFFLINE");
  }
  Hmi::flush();
}

void pwmBegin() {
  for (uint8_t i = 0; i < motorCount; ++i) {
    pinMode(forwardPins[i], OUTPUT); digitalWrite(forwardPins[i], LOW);
    pinMode(reversePins[i], OUTPUT); digitalWrite(reversePins[i], LOW);
    pinMode(enables[i], OUTPUT); digitalWrite(enables[i], LOW);
#if ESP_ARDUINO_VERSION_MAJOR >= 3
    pwmReady[i] = ledcAttach(enables[i], 1000, 8);
#else
    pwmReady[i] = ledcSetup(channels[i], 1000, 8) > 0;
    if (pwmReady[i]) ledcAttachPin(enables[i], channels[i]);
#endif
  }
}
bool pwmWriteMotor(uint8_t motor, uint8_t duty) {
  if (!pwmReady[motor]) return false;
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  return ledcWrite(enables[motor], duty);
#else
  ledcWrite(channels[motor], duty);
  return true;
#endif
}
void disableMotor(uint8_t motor) {
  pwmWriteMotor(motor, 0);
  digitalWrite(forwardPins[motor], LOW);
  digitalWrite(reversePins[motor], LOW);
}
void allOff(bool notify = true) {
  for (uint8_t i = 0; i < motorCount; ++i) disableMotor(i);
  motorRunning = false;
  nutrientRunning = false;
  hmiMotor = "OFF";
  if (notify) Link::emit("{\"type\":\"motor\",\"state\":\"off\"}");
}
void motorFault(uint8_t motor, const char *reason) {
  allOff(false);
  Link::emit(String("{\"type\":\"motor_error\",\"motor\":\"") + motorNames[motor] +
             "\",\"reason\":\"" + reason + "\"}");
}
void startMotor(uint8_t motor, uint8_t duty) {
  if (!duty) { allOff(); return; }
  if (motorRunning) return;
  if (motor == MOTOR_NUTRIENT && dosed && millis() - lastNutrientStart < 10000UL) {
    motorFault(motor, "cooldown");
    return;
  }
  allOff(false);
  if (digitalRead(BOOT_BUTTON_GPIO) == LOW) { motorFault(motor, "boot_held"); return; }
  if (!pwmReady[motor]) { motorFault(motor, "pwm_attach"); return; }
  digitalWrite(forwardPins[motor], HIGH);
  if (!pwmWriteMotor(motor, duty)) { motorFault(motor, "pwm_write"); return; }
  motorStartedAt = millis();
  motorRunning = true;
  nutrientRunning = motor == MOTOR_NUTRIENT;
  if (nutrientRunning) {
    lastNutrientStart = motorStartedAt;
    dosed = true;
  }
  hmiMotor = motor == MOTOR_NUTRIENT ? "NUT" : motor == MOTOR_FAN ? "FAN" : "PUMP";
  Link::emit(String("{\"type\":\"motor\",\"state\":\"") + motorNames[motor] + "\"}");
}
void hello() {
  Link::emit(String("{\"type\":\"hello\",\"device\":\"plant_monitor\",\"version\":1,\"nutrient\":true,\"soil_gpio\":") +
             soilPin + "}");
}
bool hasDevice(uint8_t address) {
  Wire.beginTransmission(address);
  return Wire.endTransmission() == 0;
}
bool readAht(float &temperature, float &humidity) {
  if (!hasDevice(0x38)) return false;
  Wire.beginTransmission(0x38); Wire.write(0xAC); Wire.write(0x33); Wire.write(0x00);
  if (Wire.endTransmission() != 0) return false;
  delay(85);
  if (Wire.requestFrom((uint8_t)0x38, (uint8_t)6) != 6) return false;
  uint8_t b[6]; for (uint8_t &x : b) x = Wire.read();
  if (b[0] & 0x80) return false;
  uint32_t h = ((uint32_t)b[1] << 12) | ((uint32_t)b[2] << 4) | (b[3] >> 4);
  uint32_t t = ((uint32_t)(b[3] & 0x0F) << 16) | ((uint32_t)b[4] << 8) | b[5];
  humidity = h * 100.0f / 1048576.0f;
  temperature = t * 200.0f / 1048576.0f - 50.0f;
  return true;
}
bool readBh(float &lux) {
  if (!hasDevice(0x23)) return false;
  if (Wire.requestFrom((uint8_t)0x23, (uint8_t)2) != 2) return false;
  lux = ((Wire.read() << 8) | Wire.read()) / 1.2f;
  return true;
}
String jsonNumber(float value, uint8_t decimals) {
  return isfinite(value) ? String(value, static_cast<unsigned int>(decimals)) : String("null");
}
void sample() {
  float temperature = NAN, humidity = NAN, lux = NAN;
  readAht(temperature, humidity); readBh(lux);
  int soil = analogRead(soilPin);
  lastTemperature = temperature; lastHumidity = humidity;
  lastLux = lux; lastSoil = soil;
  Link::emit(String("{\"type\":\"telemetry\",\"temperature_c\":") + jsonNumber(temperature,2) +
             ",\"humidity_pct\":" + jsonNumber(humidity,2) + ",\"lux\":" + jsonNumber(lux,1) +
             ",\"soil_adc\":" + soil + "}");
  showHmi();
}
bool parseDuty(const String &value, uint8_t &duty) {
  if (!value.length() || value.length() > 3) return false;
  for (size_t i = 0; i < value.length(); ++i) if (!isDigit(value[i])) return false;
  int number = value.toInt();
  if (number > 255) return false;
  duty = (uint8_t)number;
  return true;
}
void command(String line) {
  line.trim();
  if (line == "PING") { if (!Link::enabled) uartWatchdog.heartbeat(millis()); }
  else if (line == "HELLO") hello();
  else if (line == "START") { streaming = true; sample(); }
  else if (line == "STOP") { streaming = false; allOff(); }
  else if (line == "ALL_OFF") allOff();
  else if (line == "SOIL_PIN,7" || line == "SOIL_PIN,18") {
    allOff();
    soilPin = line == "SOIL_PIN,7" ? 7 : 18;
    lastSoil = -1;
    hello();
  } else if (line.startsWith("HMI,")) {
    int first = line.indexOf(',', 4), second = line.indexOf(',', first + 1);
    if (first > 4 && second > first && line.indexOf(',', second + 1) == -1) {
      String stage = line.substring(4, first);
      String alerts = line.substring(first + 1, second);
      String mode = line.substring(second + 1);
      bool digits = alerts.length() > 0 && alerts.length() <= 2;
      for (size_t i = 0; i < alerts.length(); ++i) if (!isDigit(alerts[i])) digits = false;
      if (stage.length() <= 13 && digits && (mode == "manual" || mode == "auto")) {
        hmiStage = stage; hmiStage.toUpperCase();
        hmiStage.replace('_', ' ');
        hmiAlerts = (uint8_t)alerts.toInt();
        hmiMode = mode == "auto" ? "AUTO" : "MANUAL";
        lastHmi = millis();
        showHmi();
      }
    }
  } else if (line.startsWith("FAN,") || line.startsWith("PUMP,") || line.startsWith("NUTRIENT,")) {
    uint8_t duty;
    if (parseDuty(line.substring(line.indexOf(',') + 1), duty)) {
      uint8_t motor = line.startsWith("NUTRIENT,") ? MOTOR_NUTRIENT : line.startsWith("FAN,") ? MOTOR_FAN : MOTOR_PUMP;
      if (!Link::enabled && duty && !uartWatchdog.fresh(millis())) {
        allOff();
      } else startMotor(motor, duty);
    }
  }
}
void setup() {
  Serial0.begin(115200);
  pinMode(BOOT_BUTTON_GPIO, INPUT_PULLUP);
  pwmBegin(); allOff(false);
  Link::begin();
  analogReadResolution(12);
  Wire.begin(SDA_PIN, SCL_PIN); Wire.setClock(100000);
  Hmi::begin(); showHmi();
  if (hasDevice(0x38)) {
    Wire.beginTransmission(0x38); Wire.write(0xBE); Wire.write(0x08); Wire.write(0x00);
    Wire.endTransmission(); delay(20);
  }
  if (hasDevice(0x23)) {
    Wire.beginTransmission(0x23); Wire.write(0x01); Wire.endTransmission();
    Wire.beginTransmission(0x23); Wire.write(0x10); Wire.endTransmission(); delay(180);
  }
  hello();
}
void loop() {
  Link::provision(motorRunning);
  if (!Link::enabled && uartWatchdog.expire(millis())) {
    allOff();
    streaming = false;
    lastHmi = 0;
    hmiMode = "MANUAL";
    showHmi();
  }
  if (Link::enabled) {
    if (Link::lost()) {
      allOff(false);
      streaming = false;
      lastHmi = 0;
      hmiMode = "MANUAL";
      Link::disconnect();
      showHmi();
    }
    String line;
    if (Link::poll(line)) command(line);
    if (!streaming && millis()-lastSample>=1000) { lastSample=millis(); showHmi(); }
  }
  for (int budget = 64; !Link::enabled && budget > 0 && Serial0.available(); --budget) {
    char c = (char)Serial0.read();
    if (c == '\n') {
      if (!discardLine) command(commandBuffer);
      commandBuffer = "";
      discardLine = false;
    } else if (c != '\r' && !discardLine) {
      if (commandBuffer.length() < 48) commandBuffer += c;
      else discardLine = true;
    }
  }
  bool bootLow = digitalRead(BOOT_BUTTON_GPIO) == LOW;
  if (bootLow && !bootWasLow) allOff();
  bootWasLow = bootLow;
  if (nutrientRunning && millis() - motorStartedAt >= 2000UL) allOff();
  if (motorRunning && millis() - motorStartedAt >= 3000UL) allOff();
  if (streaming && millis() - lastSample >= 1000) { lastSample = millis(); sample(); }
}
