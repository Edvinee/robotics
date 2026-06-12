/*
 * FaceLockingServo — ESP8266 MQTT servo driver
 * Must match config/mqtt.json on the PC.
 *
 * WIRING (3-wire servo):
 *   RED    -> 5V external supply (+)
 *   BROWN  -> ESP GND
 *   ORANGE -> D5 (GPIO14) signal ONLY
 *
 * Arduino IDE: Board = NodeMCU 1.0 or Generic ESP8266
 * Libraries: PubSubClient, Servo (ESP8266)
 */
#include <ESP8266WiFi.h>
#include <Servo.h>

// MUST be before PubSubClient.h — fixes "MQTT msgs: 0" receive bug
#define MQTT_MAX_PACKET_SIZE 1024
#include <PubSubClient.h>

// -------- WiFi (edit for your network) --------
const char* WIFI_SSID = "EdNet";
const char* WIFI_PASS = "Huawei@123";

// -------- MQTT (match config/mqtt.json) --------
const char* MQTT_HOST = "157.173.101.159";
const uint16_t MQTT_PORT = 1883;
const char* TOPIC_MOVE = "vision/team213/movement";
const char* TOPIC_HB = "vision/team213/heartbeat";

// -------- Servo D5 / GPIO14 --------
Servo myServo;
const int SERVO_PIN = 14;
const int SERVO_STEP = 2;
int currentAngle = 90;
int sweepStep = SERVO_STEP;

bool isSearching = false;
unsigned long mqttMsgCount = 0;
unsigned long lastMoveMs = 0;
unsigned long lastPcMs = 0;
unsigned long lastMqttTryMs = 0;
unsigned long mqttConnectMs = 0;
unsigned long lastStatusMs = 0;
unsigned long lastResubMs = 0;
unsigned long lastHbMs = 0;

char mqttClientId[32];

WiFiClient wifiClient;
PubSubClient mqtt(wifiClient);

// -------- Servo --------
void writeServo(int angle) {
  if (angle < 0) angle = 0;
  if (angle > 180) angle = 180;
  currentAngle = angle;
  myServo.write(currentAngle);
  Serial.print("Servo -> ");
  Serial.println(currentAngle);
}

void moveServo(int delta) {
  writeServo(currentAngle + delta);
}

void servoSelfTest() {
  Serial.println("=== SERVO SELF TEST ===");
  writeServo(45);
  delay(800);
  writeServo(135);
  delay(800);
  writeServo(90);
  Serial.println("=== SELF TEST DONE ===");
}

void fallbackSweep() {
  static unsigned long lastSweepMs = 0;
  unsigned long now = millis();
  if (now - lastSweepMs < 350) return;
  lastSweepMs = now;

  currentAngle += sweepStep;
  if (currentAngle >= 175) {
    currentAngle = 175;
    sweepStep = -SERVO_STEP;
  } else if (currentAngle <= 5) {
    currentAngle = 5;
    sweepStep = SERVO_STEP;
  }
  myServo.write(currentAngle);
  Serial.print("Fallback sweep -> ");
  Serial.println(currentAngle);
}

// -------- JSON parse (no String heap in callback) --------
bool jsonLockedFalse(const char* msg) {
  const char* p = strstr(msg, "\"locked\"");
  if (!p) return false;
  p = strchr(p, ':');
  if (!p) return false;
  while (*p && (*p == ':' || *p == ' ')) p++;
  return strncmp(p, "false", 5) == 0;
}

void extractStatus(const char* msg, char* out, size_t outLen) {
  out[0] = '\0';
  const char* key = strstr(msg, "\"status\"");
  if (!key) return;
  const char* colon = strchr(key, ':');
  if (!colon) return;
  const char* q1 = strchr(colon, '"');
  if (!q1) return;
  const char* q2 = strchr(q1 + 1, '"');
  if (!q2) return;
  size_t n = (size_t)(q2 - (q1 + 1));
  if (n >= outLen) n = outLen - 1;
  memcpy(out, q1 + 1, n);
  out[n] = '\0';
}

void handleCommand(const char* status, bool locked) {
  lastPcMs = millis();

  Serial.print("CMD: ");
  Serial.print(status);
  Serial.print(" locked=");
  Serial.println(locked ? "true" : "false");

  if (strstr(status, "MOVED_LEFT")) {
    isSearching = !locked;
    lastMoveMs = millis();
    moveServo(-SERVO_STEP);
  } else if (strstr(status, "MOVED_RIGHT")) {
    isSearching = !locked;
    lastMoveMs = millis();
    moveServo(SERVO_STEP);
  } else if (strstr(status, "STOPPED") || strstr(status, "CENTERED")) {
    isSearching = false;
  } else if (strstr(status, "SCAN") || strstr(status, "OUT_OF_FRAME")) {
    isSearching = true;
    if (!locked) {
      lastMoveMs = millis();
      moveServo(sweepStep > 0 ? SERVO_STEP : -SERVO_STEP);
    }
  }
}

void onMqttMessage(char* topic, byte* payload, unsigned int length) {
  if (length > 240) length = 240;

  char buf[241];
  memcpy(buf, payload, length);
  buf[length] = '\0';

  mqttMsgCount++;
  Serial.print("MQTT #");
  Serial.print(mqttMsgCount);
  Serial.print(" [");
  Serial.print(topic);
  Serial.print("] ");
  Serial.println(buf);

  char status[32];
  extractStatus(buf, status, sizeof(status));
  if (status[0] == '\0') {
    strncpy(status, buf, sizeof(status) - 1);
  }

  bool locked = !jsonLockedFalse(buf);
  handleCommand(status, locked);
}

// -------- WiFi / MQTT --------
void connectWiFi() {
  Serial.println("Connecting WiFi...");
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASS);

  for (int i = 0; i < 40 && WiFi.status() != WL_CONNECTED; i++) {
    delay(500);
    Serial.print(".");
  }

  if (WiFi.status() == WL_CONNECTED) {
    Serial.println("\nWiFi OK");
    Serial.println(WiFi.localIP());
    WiFi.setSleepMode(WIFI_NONE_SLEEP);
  } else {
    Serial.println("\nWiFi FAILED");
  }
}

bool subscribeTopics() {
  bool okMove = mqtt.subscribe(TOPIC_MOVE);
  Serial.print("Subscribe ");
  Serial.print(TOPIC_MOVE);
  Serial.println(okMove ? " OK" : " FAILED");

  for (int i = 0; i < 20; i++) {
    mqtt.loop();
    yield();
  }
  return okMove;
}

bool connectMqtt() {
  if (WiFi.status() != WL_CONNECTED) return false;

  Serial.print("MQTT connect ");
  Serial.print(MQTT_HOST);
  Serial.print(":");
  Serial.print(MQTT_PORT);
  Serial.print(" as ");
  Serial.println(mqttClientId);

  if (!mqtt.connect(mqttClientId)) {
    Serial.print("MQTT FAIL rc=");
    Serial.println(mqtt.state());
    return false;
  }

  Serial.println("MQTT OK");
  delay(100);
  subscribeTopics();

  mqttConnectMs = millis();
  lastResubMs = mqttConnectMs;
  isSearching = true;
  lastMoveMs = millis();
  writeServo(90);
  return true;
}

void ensureMqtt() {
  if (mqtt.connected()) return;

  unsigned long now = millis();
  if (now - lastMqttTryMs < 3000) return;
  lastMqttTryMs = now;

  connectMqtt();
}

void printStatus() {
  Serial.println("--- STATUS ---");
  Serial.print("WiFi: ");
  Serial.println(WiFi.status() == WL_CONNECTED ? WiFi.localIP().toString() : "OFF");
  Serial.print("MQTT: ");
  Serial.println(mqtt.connected() ? "connected" : "disconnected");
  Serial.print("Broker: ");
  Serial.println(MQTT_HOST);
  Serial.print("Searching: ");
  Serial.println(isSearching ? "yes" : "no");
  Serial.print("Angle: ");
  Serial.println(currentAngle);
  Serial.print("MQTT msgs: ");
  Serial.println(mqttMsgCount);
  Serial.print("Last PC cmd: ");
  Serial.print((millis() - lastPcMs) / 1000);
  Serial.println(" s ago");
  Serial.println("--------------");
}

void setup() {
  Serial.begin(115200);
  delay(300);
  Serial.println("\nFaceLockingServo ESP8266");

  snprintf(mqttClientId, sizeof(mqttClientId), "esp8266_%08X", ESP.getChipId());

  myServo.attach(SERVO_PIN, 600, 2400);
  servoSelfTest();

  connectWiFi();

  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setCallback(onMqttMessage);
  mqtt.setBufferSize(1024);
  mqtt.setKeepAlive(15);

  lastPcMs = millis();
  lastMoveMs = millis();
  ensureMqtt();
}

void loop() {
  if (WiFi.status() != WL_CONNECTED) {
    connectWiFi();
  }

  ensureMqtt();

  if (mqtt.connected()) {
    for (int i = 0; i < 10; i++) {
      mqtt.loop();
      yield();
    }
  }

  unsigned long now = millis();

  if (mqtt.connected() && mqttMsgCount == 0 && mqttConnectMs > 0 &&
      now - mqttConnectMs > 20000) {
    Serial.println("No PC messages — reconnect MQTT...");
    mqtt.disconnect();
    delay(50);
    mqttConnectMs = 0;
    lastMqttTryMs = 0;
  }

  if (mqtt.connected() && mqttMsgCount == 0 && now - lastResubMs > 5000) {
    lastResubMs = now;
    Serial.println("Re-subscribe...");
    subscribeTopics();
  }

  if (isSearching && now - lastMoveMs > 700) {
    fallbackSweep();
  }

  if (now - lastStatusMs > 5000) {
    lastStatusMs = now;
    printStatus();
    if (mqttMsgCount == 0 && mqtt.connected()) {
      Serial.println("Run on PC: python -m src.mqtt_esp_check");
      Serial.println("Then: python -m src.vision_node --name Sabo");
    }
  }

  if (mqtt.connected() && now - lastHbMs > 5000) {
    lastHbMs = now;
    mqtt.publish(TOPIC_HB, "{\"node\":\"esp8266\",\"status\":\"ONLINE\"}");
  }
}
