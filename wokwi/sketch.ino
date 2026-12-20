#include <WiFi.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>

// ============================================================================
// GREEN WAVE - ESP32 Signal Controller & Edge Acoustic Node (Wokwi Demo)
// Matches Python backend: green-wave-backend/mqtt_bridge.py
//
// SAFETY NOTE: Prototype simulation ONLY. Never connect directly to live
// public traffic signal controllers. Public HiveMQ broker is used strictly
// for non-sensitive demonstration payloads.
// ============================================================================

// Wi-Fi & MQTT Config
const char* ssid = "Wokwi-GUEST";
const char* password = "";
const char* mqtt_server = "broker.hivemq.com";
const int mqtt_port = 1883;

const char* JUNCTION_ID = "JNC-01";
const char* NODE_ID = "AC-01";
const char* cmd_topic = "greenwave/navimumbai/v1/junction/JNC-01/command";
const char* acoustic_pub_topic = "greenwave/navimumbai/v1/junction/JNC-01/acoustic_event";
const char* status_pub_topic = "greenwave/navimumbai/v1/junction/JNC-01/status";

// GPIO Pins (matches diagram.json)
// Hardware note: GPIO 12 is a strapping pin on physical ESP32 boards;
// remap to a safe GPIO (e.g., GPIO 32) if deploying to real hardware.
const int NS_RED = 25, NS_YEL = 26, NS_GRN = 27;
const int EW_RED = 14, EW_YEL = 12, EW_GRN = 13;
const int VMS_LED = 18;
const int SIREN_BTN = 4;

WiFiClient espClient;
PubSubClient client(espClient);

// Signal State
String currentMode = "NORMAL";        // NORMAL, FLUSH, RECOVERY
String greenVector = "AUTO_CYCLE";    // NORTH, SOUTH, EAST, WEST, AUTO_CYCLE
int flushDurationSec = 0;
int perpBonusSec = 0;

// Timing (non-blocking)
unsigned long lastCycleMillis = 0;
unsigned long lastReconnectAttempt = 0;
unsigned long lastHeartbeatMillis = 0;
unsigned long lastBtnPress = 0;
unsigned long flushStartedMillis = 0;
int cyclePhase = 0; // 0: NS Green, 1: NS Yellow, 2: EW Green, 3: EW Yellow

// Demo cycle durations (compressed for live judges' visualization)
const unsigned long BASE_NS_GREEN_MS = 5000;
const unsigned long BASE_EW_GREEN_MS = 5000;
const unsigned long YELLOW_MS = 1500;
const unsigned long RECONNECT_INTERVAL_MS = 3000;
const unsigned long HEARTBEAT_INTERVAL_MS = 10000;
const unsigned long BTN_DEBOUNCE_MS = 3000;

void setLights(bool nsR, bool nsY, bool nsG, bool ewR, bool ewY, bool ewG) {
  digitalWrite(NS_RED, nsR);
  digitalWrite(NS_YEL, nsY);
  digitalWrite(NS_GRN, nsG);
  digitalWrite(EW_RED, ewR);
  digitalWrite(EW_YEL, ewY);
  digitalWrite(EW_GRN, ewG);
}

void publishStatusAck(const char* eventId) {
  if (!client.connected()) return;
  StaticJsonDocument<256> ack;
  ack["junction_id"] = JUNCTION_ID;
  ack["node_id"] = NODE_ID;
  ack["mode"] = currentMode;
  ack["green_vector"] = greenVector;
  ack["perpendicular_bonus_sec"] = perpBonusSec;
  ack["uptime_sec"] = millis() / 1000;
  if (eventId && strlen(eventId) > 0) {
    ack["ack_event_id"] = eventId;
  }
  char buffer[256];
  serializeJson(ack, buffer);
  client.publish(status_pub_topic, buffer, false);
}

bool isEastWestVector(const String& vec) {
  return (vec == "EAST" || vec == "WEST");
}

void mqttCallback(char* topic, byte* payload, unsigned int length) {
  StaticJsonDocument<512> doc;
  DeserializationError err = deserializeJson(doc, payload, length);
  if (err) {
    Serial.print("[MQTT ERROR] JSON parse failed: ");
    Serial.println(err.c_str());
    return;
  }

  // Validate junction_id if provided
  if (!doc["junction_id"].isNull()) {
    String targetId = doc["junction_id"].as<String>();
    if (targetId != JUNCTION_ID) {
      Serial.print("[MQTT IGNORE] Command intended for ");
      Serial.println(targetId);
      return;
    }
  }

  if (doc["mode"].isNull()) {
    Serial.println("[MQTT ERROR] Missing 'mode' field in command.");
    return;
  }

  String newMode = doc["mode"].as<String>();
  String newVector = doc["green_vector"].isNull() ? "AUTO_CYCLE" : doc["green_vector"].as<String>();
  int newFlushDur = doc["flush_duration_sec"] | 0;
  int newBonusSec = doc["perpendicular_bonus_sec"] | 0;
  const char* eventId = doc["event_id"] | "";

  if (newMode != "NORMAL" && newMode != "FLUSH" && newMode != "RECOVERY") {
    Serial.print("[MQTT ERROR] Unknown mode: ");
    Serial.println(newMode);
    return;
  }

  currentMode = newMode;
  greenVector = newVector;
  flushDurationSec = newFlushDur;
  perpBonusSec = newBonusSec;

  Serial.println("\n==========================================");
  Serial.print("[MQTT CMD] Mode=");
  Serial.print(currentMode);
  Serial.print(" Vector=");
  Serial.print(greenVector);
  Serial.print(" Event=");
  Serial.println(eventId);

  if (currentMode == "FLUSH") {
    flushStartedMillis = millis();
    Serial.print(">>> GREEN WAVE FLUSH! Holding ");
    Serial.print(isEastWestVector(greenVector) ? "EW" : "NS");
    Serial.print(" Green for ");
    Serial.print(flushDurationSec);
    Serial.println("s <<<");
    if (isEastWestVector(greenVector)) {
      setLights(true, false, false, false, false, true);
    } else {
      setLights(false, false, true, true, false, false);
    }
    digitalWrite(VMS_LED, HIGH);
  } else if (currentMode == "RECOVERY") {
    Serial.print(">>> CORRIDOR RECOVERY! Cross-traffic bonus +");
    Serial.print(perpBonusSec);
    Serial.println("s per cycle (demo time-scaled on LEDs) <<<");
    digitalWrite(VMS_LED, LOW);
    cyclePhase = 2; // Give EW cross-traffic green immediately first
    lastCycleMillis = millis();
  } else {
    Serial.println(">>> NORMAL ATCS SCHEDULE RESTORED <<<");
    digitalWrite(VMS_LED, LOW);
    cyclePhase = 0;
    lastCycleMillis = millis();
  }
  Serial.println("==========================================\n");

  publishStatusAck(eventId);
}

void attemptReconnectMQTT() {
  unsigned long now = millis();
  if (now - lastReconnectAttempt < RECONNECT_INTERVAL_MS) {
    return; // Non-blocking: signal cycle keeps running safely offline!
  }
  lastReconnectAttempt = now;

  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("[WIFI] Disconnected; signal continues fail-safe NORMAL cycle.");
    return;
  }

  Serial.print("[MQTT] Connecting to HiveMQ...");
  String clientId = "ESP32-" + String(JUNCTION_ID) + "-" + String(random(0xffff), HEX);
  if (client.connect(clientId.c_str())) {
    Serial.println(" CONNECTED!");
    client.subscribe(cmd_topic);
    Serial.print("[MQTT] Subscribed to: ");
    Serial.println(cmd_topic);
    publishStatusAck("BOOT");
  } else {
    Serial.print(" failed, rc=");
    Serial.print(client.state());
    Serial.println(" (will retry non-blocking)");
  }
}

void publishAcousticTrigger() {
  StaticJsonDocument<256> evt;
  evt["node_id"] = NODE_ID;
  evt["junction_id"] = JUNCTION_ID;
  evt["approach_vector"] = "NORTH";
  evt["doppler_approaching"] = true;
  evt["confidence"] = 0.94;
  evt["queue_density_vehicles"] = 45;
  evt["source"] = "EDGE_ACOUSTIC_MQTT";

  char buffer[256];
  serializeJson(evt, buffer);

  if (client.connected()) {
    bool ok = client.publish(acoustic_pub_topic, buffer, false);
    Serial.print("[EDGE ACOUSTIC] Published Doppler siren event -> ");
    Serial.println(ok ? "OK" : "FAILED");
  } else {
    Serial.println("[EDGE ACOUSTIC] MQTT offline! Cannot publish trigger.");
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(NS_RED, OUTPUT);
  pinMode(NS_YEL, OUTPUT);
  pinMode(NS_GRN, OUTPUT);
  pinMode(EW_RED, OUTPUT);
  pinMode(EW_YEL, OUTPUT);
  pinMode(EW_GRN, OUTPUT);
  pinMode(VMS_LED, OUTPUT);
  pinMode(SIREN_BTN, INPUT_PULLUP);

  // Start in safe initial signal phase
  setLights(false, false, true, true, false, false);
  lastCycleMillis = millis();

  WiFi.begin(ssid, password);
  Serial.print("[WIFI] Connecting to Wokwi-GUEST");
  unsigned long wifiWaitStart = millis();
  while (WiFi.status() != WL_CONNECTED && (millis() - wifiWaitStart < 10000)) {
    delay(250);
    Serial.print(".");
  }
  Serial.println(WiFi.status() == WL_CONNECTED ? " OK!" : " TIMEOUT (fail-safe cycle active)");

  client.setServer(mqtt_server, mqtt_port);
  client.setBufferSize(512);
  client.setCallback(mqttCallback);
}

void loop() {
  if (!client.connected()) {
    attemptReconnectMQTT();
  } else {
    client.loop();
  }

  unsigned long now = millis();

  // Periodic status heartbeat for dashboard hardware acknowledgement
  if (client.connected() && (now - lastHeartbeatMillis >= HEARTBEAT_INTERVAL_MS)) {
    lastHeartbeatMillis = now;
    publishStatusAck("");
  }

  // Edge Acoustic Siren Button (active LOW with debounce)
  if (digitalRead(SIREN_BTN) == LOW && (now - lastBtnPress > BTN_DEBOUNCE_MS)) {
    lastBtnPress = now;
    Serial.println("[EDGE ACOUSTIC NODE] Doppler Siren Button Pressed!");
    publishAcousticTrigger();
  }

  // FLUSH Mode: hold requested approach green & strobe blue VMS alert LED
  if (currentMode == "FLUSH") {
    if (isEastWestVector(greenVector)) {
      setLights(true, false, false, false, false, true);
    } else {
      setLights(false, false, true, true, false, false);
    }
    digitalWrite(VMS_LED, (now / 300) % 2);

    // Local hardware safety timeout if backend stops communicating
    unsigned long maxLocalFlushMs = (unsigned long)(max(flushDurationSec, 15) + 30) * 1000UL;
    if (flushStartedMillis > 0 && (now - flushStartedMillis > maxLocalFlushMs)) {
      Serial.println("[FAIL-SAFE] Local flush timeout reached; returning to NORMAL cycle.");
      currentMode = "NORMAL";
      greenVector = "AUTO_CYCLE";
      digitalWrite(VMS_LED, LOW);
      cyclePhase = 0;
      lastCycleMillis = now;
    }
    return;
  }

  // NORMAL & RECOVERY Cycle State Machine
  unsigned long bonusDemoMs = (currentMode == "RECOVERY")
      ? min((unsigned long)max(perpBonusSec, 12) * 333UL, 6000UL)
      : 0UL;
  unsigned long nsGreenTime = BASE_NS_GREEN_MS;
  unsigned long ewGreenTime = BASE_EW_GREEN_MS + bonusDemoMs;

  if (cyclePhase == 0) {
    setLights(false, false, true, true, false, false); // NS Green, EW Red
    if (now - lastCycleMillis >= nsGreenTime) {
      cyclePhase = 1;
      lastCycleMillis = now;
    }
  } else if (cyclePhase == 1) {
    setLights(false, true, false, true, false, false); // NS Yellow, EW Red
    if (now - lastCycleMillis >= YELLOW_MS) {
      cyclePhase = 2;
      lastCycleMillis = now;
    }
  } else if (cyclePhase == 2) {
    setLights(true, false, false, false, false, true); // NS Red, EW Green
    if (now - lastCycleMillis >= ewGreenTime) {
      cyclePhase = 3;
      lastCycleMillis = now;
    }
  } else {
    setLights(true, false, false, false, true, false); // NS Red, EW Yellow
    if (now - lastCycleMillis >= YELLOW_MS) {
      cyclePhase = 0;
      lastCycleMillis = now;
    }
  }
}
