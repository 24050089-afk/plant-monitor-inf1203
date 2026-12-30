#include <Arduino.h>
#include <Wire.h>
#include <esp_arduino_version.h>

// Sơ đồ chân trong So_do_chan_dau_noi_Smart_Garden.docx.
constexpr uint8_t SDA_PIN = 8, SCL_PIN = 9, BOOT_BUTTON_GPIO = 0;
constexpr uint8_t FAN_EN = 17, FAN_IN1 = 16, FAN_IN2 = 15;
constexpr uint8_t PUMP_EN = 4, PUMP_IN3 = 6, PUMP_IN4 = 5;
constexpr uint8_t AHT_ADDR = 0x38, BH_ADDR = 0x23, OLED_ADDR = 0x3C;
uint8_t model = 1, soilPin = 7;
bool streaming = false, bootWasLow = false;
unsigned long lastSample = 0, motorStartedAt = 0;
bool motorRunning = false;
String commandBuffer;

void pwmBegin() {
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcAttach(FAN_EN, 1000, 8);
  ledcAttach(PUMP_EN, 1000, 8);
#else
  ledcSetup(0, 1000, 8); ledcAttachPin(FAN_EN, 0);
  ledcSetup(1, 1000, 8); ledcAttachPin(PUMP_EN, 1);
#endif
}
void pwmFan(uint8_t duty) {
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcWrite(FAN_EN, duty);
#else
  ledcWrite(0, duty);
#endif
}
void pwmPump(uint8_t duty) {
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcWrite(PUMP_EN, duty);
#else
  ledcWrite(1, duty);
#endif
}
void allOff() {
  pwmFan(0); pwmPump(0);
  digitalWrite(FAN_IN1, LOW); digitalWrite(FAN_IN2, LOW);
  digitalWrite(PUMP_IN3, LOW); digitalWrite(PUMP_IN4, LOW);
  motorRunning = false;
  Serial.println("MOTOR,OFF");
}
void startMotor(bool fan, uint8_t duty) {
  allOff();
  if (!duty || digitalRead(BOOT_BUTTON_GPIO) == LOW) return;
  if (fan) {
    digitalWrite(FAN_IN1, HIGH); digitalWrite(FAN_IN2, LOW); pwmFan(duty);
    Serial.print("MOTOR,FAN,");
  } else {
    digitalWrite(PUMP_IN3, HIGH); digitalWrite(PUMP_IN4, LOW); pwmPump(duty);
    Serial.print("MOTOR,PUMP,");
  }
  Serial.println(duty);
  motorStartedAt = millis();
  motorRunning = true;
}

bool hasDevice(uint8_t address) {
  Wire.beginTransmission(address);
  return Wire.endTransmission() == 0;
}
void scanI2c() {
  Serial.print("SCAN");
  for (uint8_t address = 1; address < 127; address++) {
    if (hasDevice(address)) Serial.printf(",%02X", address);
  }
  Serial.println();
}
bool readAht(float &temperature, float &humidity) {
  if (!hasDevice(AHT_ADDR)) return false;
  Wire.beginTransmission(AHT_ADDR); Wire.write(0xAC); Wire.write(0x33); Wire.write(0x00);
  if (Wire.endTransmission() != 0) return false;
  delay(85);
  if (Wire.requestFrom(AHT_ADDR, (uint8_t)6) != 6) return false;
  uint8_t b[6]; for (uint8_t &x : b) x = Wire.read();
  if (b[0] & 0x80) return false;
  uint32_t h = ((uint32_t)b[1] << 12) | ((uint32_t)b[2] << 4) | (b[3] >> 4);
  uint32_t t = ((uint32_t)(b[3] & 0x0F) << 16) | ((uint32_t)b[4] << 8) | b[5];
  humidity = h * 100.0f / 1048576.0f;
  temperature = t * 200.0f / 1048576.0f - 50.0f;
  return true;
}
bool readBh(float &lux) {
  if (!hasDevice(BH_ADDR)) return false;
  if (Wire.requestFrom(BH_ADDR, (uint8_t)2) != 2) return false;
  lux = ((Wire.read() << 8) | Wire.read()) / 1.2f;
  return true;
}
void sample() {
  float temperature = NAN, humidity = NAN, lux = NAN;
  readAht(temperature, humidity);
  readBh(lux);
  int soil = analogRead(soilPin);
  Serial.print("DATA,"); Serial.print(temperature, 2); Serial.print(',');
  Serial.print(humidity, 2); Serial.print(','); Serial.print(lux, 1);
  Serial.print(','); Serial.println(soil);
}

void oledCommand(uint8_t cmd) {
  Wire.beginTransmission(OLED_ADDR); Wire.write(0x00); Wire.write(cmd); Wire.endTransmission();
}
void oledPattern(bool visible) {
  if (!hasDevice(OLED_ADDR)) { Serial.println("ERR,OLED_NOT_FOUND"); return; }
  const uint8_t init[] = {0xAE, 0xD5, 0x80, 0xA8, 0x3F, 0xD3, 0x00,
    0x40, 0x8D, 0x14, 0x20, 0x02, 0xA1, 0xC8, 0xDA, 0x12,
    0x81, 0x7F, 0xD9, 0xF1, 0xDB, 0x40, 0xA4, 0xA6, 0xAF};
  for (uint8_t cmd : init) oledCommand(cmd);
  for (uint8_t page = 0; page < 8; page++) {
    oledCommand(0xB0 | page); oledCommand(0x00); oledCommand(0x10);
    for (uint8_t block = 0; block < 8; block++) {
      Wire.beginTransmission(OLED_ADDR); Wire.write(0x40);
      for (uint8_t x = 0; x < 16; x++) Wire.write(visible && page % 2 == 0 ? 0xFF : 0x00);
      Wire.endTransmission();
    }
  }
  Serial.println(visible ? "OLED,TEST" : "OLED,CLEAR");
}

void handleCommand(String line) {
  line.trim();
  if (line == "HELLO") {
    Serial.printf("HELLO,SMART_GARDEN,1,%d\n", model);
  } else if (line == "SCAN") {
    scanI2c();
  } else if (line == "STATUS") {
    sample();
  } else if (line == "STREAM,1") {
    streaming = true; Serial.println("STREAM,1");
  } else if (line == "STREAM,0") {
    streaming = false; Serial.println("STREAM,0");
  } else if (line == "MODEL,1" || line == "MODEL,2") {
    allOff(); model = line.charAt(6) - '0'; soilPin = model == 1 ? 7 : 18;
    Serial.printf("MODEL,%d,GPIO%d\n", model, soilPin);
    sample();
  } else if (line == "ALL_OFF") {
    allOff();
  } else if (line.startsWith("FAN,") || line.startsWith("PUMP,")) {
    int comma = line.indexOf(',');
    String value = line.substring(comma + 1);
    if (!value.length() || value.toInt() < 0 || value.toInt() > 255) Serial.println("ERR,BAD_PWM");
    else startMotor(line.startsWith("FAN,"), (uint8_t)value.toInt());
  } else if (line == "OLED,TEST") {
    oledPattern(true);
  } else if (line == "OLED,CLEAR") {
    oledPattern(false);
  } else if (line.length()) {
    Serial.println("ERR,UNKNOWN_COMMAND");
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(BOOT_BUTTON_GPIO, INPUT_PULLUP);
  pinMode(FAN_IN1, OUTPUT); pinMode(FAN_IN2, OUTPUT);
  pinMode(PUMP_IN3, OUTPUT); pinMode(PUMP_IN4, OUTPUT);
  pwmBegin(); allOff();
  analogReadResolution(12);
  Wire.begin(SDA_PIN, SCL_PIN);
  Wire.setClock(100000);
  if (hasDevice(AHT_ADDR)) {
    Wire.beginTransmission(AHT_ADDR); Wire.write(0xBE); Wire.write(0x08); Wire.write(0x00);
    Wire.endTransmission(); delay(20);
  }
  if (hasDevice(BH_ADDR)) {
    Wire.beginTransmission(BH_ADDR); Wire.write(0x01); Wire.endTransmission();
    Wire.beginTransmission(BH_ADDR); Wire.write(0x10); Wire.endTransmission(); delay(180);
  }
  Serial.println("READY,SMART_GARDEN");
}
void loop() {
  while (Serial.available()) {
    char c = (char)Serial.read();
    if (c == '\n') { handleCommand(commandBuffer); commandBuffer = ""; }
    else if (c != '\r') { if (commandBuffer.length() < 80) commandBuffer += c; else commandBuffer = ""; }
  }
  bool bootLow = digitalRead(BOOT_BUTTON_GPIO) == LOW;
  if (bootLow && !bootWasLow) { allOff(); Serial.println("BOOT,1"); }
  bootWasLow = bootLow;
  if (motorRunning && millis() - motorStartedAt >= 3000UL) allOff();
  if (streaming && millis() - lastSample >= 1000) { lastSample = millis(); sample(); }
}
