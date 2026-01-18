#include <Arduino.h>

#define SYSLED 25u  // LED integrado Nano 33 BLE

// -------------------------
// Estados
// -------------------------
enum Mode : uint8_t { IDLE, SAMPLING, PAUSED, STOPPED, STOP_ANIM };
Mode mode = IDLE;

// -------------------------
// Timings LED (modos)
// -------------------------
const uint32_t BLINK_FAST_MS = 250;   // START: parpadeo rapido
const uint32_t BLINK_SLOW_MS = 800;   // PAUSE: parpadeo lento
const uint32_t STOP_BLINK_MS = 600;   // STOP: parpadeo lento (anim)
const uint8_t  STOP_BLINKS   = 2;     // 2 ciclos ON->OFF

// -------------------------
// Timings LED (eventos)
// -------------------------
const uint32_t SERIAL_PULSE_MS = 5000; // al conectarse por Serial: LED ON 5s

// -------------------------
// LED driver
// -------------------------
static uint32_t ledLastToggle = 0;
static bool ledState = false;

// Animacion STOP
static uint8_t stopCyclesDone = 0;  // ciclos ON->OFF completados
static bool stopPhaseOn = false;

// Pulso por conexión Serial
static bool serialWasConnected = false;
static bool serialPulseActive = false;
static uint32_t serialPulseStart = 0;

void setLed(bool on) {
  ledState = on;
  digitalWrite(SYSLED, on ? HIGH : LOW);
}

String readLine() {
  static String line;
  while (Serial.available()) {
    char c = (char)Serial.read();
    if (c == '\r') continue;
    if (c == '\n') {
      String out = line;
      line = "";
      out.trim();
      return out;
    } else {
      line += c;
      if (line.length() > 120) line.remove(0, line.length() - 120);
    }
  }
  return "";
}

void enterStopAnimation(uint32_t now) {
  mode = STOP_ANIM;
  stopCyclesDone = 0;
  stopPhaseOn = false;
  ledLastToggle = now;
  setLed(false);
}

// Actualiza LED según estados, pero respetando el pulso de conexión si está activo
void ledUpdate(uint32_t now) {
  // 1) Pulso por conexión Serial tiene prioridad (LED ON fijo 5s)
  if (serialPulseActive) {
    if (now - serialPulseStart >= SERIAL_PULSE_MS) {
      serialPulseActive = false;
      // al terminar el pulso no forzamos nada: cae al comportamiento del modo
    } else {
      setLed(true);
      return;
    }
  }

  // 2) Patrones por modo
  switch (mode) {
    case SAMPLING: {
      if (now - ledLastToggle >= BLINK_FAST_MS) {
        ledLastToggle = now;
        setLed(!ledState);
      }
    } break;

    case PAUSED: {
      if (now - ledLastToggle >= BLINK_SLOW_MS) {
        ledLastToggle = now;
        setLed(!ledState);
      }
    } break;

    case STOP_ANIM: {
      if (now - ledLastToggle >= STOP_BLINK_MS) {
        ledLastToggle = now;

        if (!stopPhaseOn) {
          stopPhaseOn = true;
          setLed(true);
        } else {
          stopPhaseOn = false;
          setLed(false);
          stopCyclesDone++;

          if (stopCyclesDone >= STOP_BLINKS) {
            mode = STOPPED;
            setLed(false);
          }
        }
      }
    } break;

    case IDLE:
    case STOPPED:
    default:
      setLed(false);
      break;
  }
}

void handleCommand(const String& cmdRaw, uint32_t now) {
  if (cmdRaw.length() == 0) return;

  String cmd = cmdRaw;
  cmd.toUpperCase();

  if (cmd == "START") {
    mode = SAMPLING;
    ledLastToggle = now;
    setLed(true);
    Serial.println("ACK:START");

  } else if (cmd == "PAUSE") {
    mode = PAUSED;
    ledLastToggle = now;
    setLed(true);
    Serial.println("ACK:PAUSE");

  } else if (cmd == "STOP") {
    Serial.println("ACK:STOP");
    enterStopAnimation(now);

  } else if (cmd == "STATUS") {
    Serial.print("MODE:");
    switch (mode) {
      case IDLE:      Serial.println("IDLE"); break;
      case SAMPLING:  Serial.println("SAMPLING"); break;
      case PAUSED:    Serial.println("PAUSED"); break;
      case STOP_ANIM: Serial.println("STOP_ANIM"); break;
      case STOPPED:   Serial.println("STOPPED"); break;
    }

  } else if (cmd == "PING") {
    Serial.println("PONG");

  } else {
    Serial.print("ERR:UNKNOWN_CMD:");
    Serial.println(cmdRaw);
  }
}

void setup() {
  pinMode(SYSLED, OUTPUT);
  setLed(false);

  // Boot: LED ON 3s -> OFF
  setLed(true);
  delay(3000);
  setLed(false);

  Serial.begin(115200);

  // Espera corta opcional para ver banner si ya abrieron el puerto
  uint32_t t0 = millis();
  while (!Serial && (millis() - t0 < 2000)) {}

  if (Serial) {
    Serial.println("NANO33BLE_CTRL:v2");
    Serial.println("CMDS: START | PAUSE | STOP | STATUS | PING");
  }

  mode = IDLE;
}

void loop() {
  uint32_t now = millis();

  // Detectar conexión Serial (cuando tu interfaz abre el puerto)
  bool serialIsConnected = (bool)Serial;

  // Flanco: desconectado -> conectado
  if (!serialWasConnected && serialIsConnected) {
    serialPulseActive = true;
    serialPulseStart = now;
    Serial.println("STATUS:serial_connected");
  }
  serialWasConnected = serialIsConnected;

  // LED según pulso/mode
  ledUpdate(now);

  // Heartbeat (opcional, útil para detección)
  static uint32_t lastHB = 0;
  if (serialIsConnected && (now - lastHB >= 1000)) {
    lastHB = now;
    Serial.println("HB");
  }

  // Leer comandos
  if (serialIsConnected) {
    String line = readLine();
    if (line.length()) handleCommand(line, now);
  }

  // Aquí luego metemos muestreo real:
  // if (mode == SAMPLING) { ... }
  // if (mode == PAUSED)   { ... }
}
