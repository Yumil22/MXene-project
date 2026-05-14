#include <Arduino.h>
#include <SPI.h>
#include <math.h>

// -------------------- LED / Estados --------------------
#define SYSLED 25u

static const uint32_t BOOT_LED_MS = 3000;
static const uint32_t CONN_LED_MS = 5000;

enum Mode : uint8_t { IDLE, SAMPLING, PAUSED, STOP_ANIM, STOPPED };
Mode mode = IDLE;

static const uint32_t BLINK_FAST_MS = 250;   // START
static const uint32_t BLINK_SLOW_MS = 800;   // PAUSE
static const uint32_t STOP_BLINK_MS = 600;   // STOP anim
static const uint8_t  STOP_BLINKS   = 2;

static bool ledState = false;
static uint32_t ledLastToggle = 0;

static bool serialPulseActive = false;
static uint32_t serialPulseStart = 0;
static bool serialWasOpen = false; // basado en DTR

static uint8_t stopCyclesDone = 0;
static bool stopPhaseOn = false;

static inline void setLed(bool on) {
  ledState = on;
  digitalWrite(SYSLED, on ? HIGH : LOW);
}

static void enterStopAnimation(uint32_t now) {
  mode = STOP_ANIM;
  stopCyclesDone = 0;
  stopPhaseOn = false;
  ledLastToggle = now;
  setLed(false);
}

static void ledUpdate(uint32_t now) {
  // Pulso al conectar (LED ON fijo)
  if (serialPulseActive) {
    if (now - serialPulseStart >= CONN_LED_MS) {
      serialPulseActive = false;
    } else {
      setLed(true);
      return;
    }
  }

  switch (mode) {
    case SAMPLING:
      if (now - ledLastToggle >= BLINK_FAST_MS) {
        ledLastToggle = now;
        setLed(!ledState);
      }
      break;

    case PAUSED:
      if (now - ledLastToggle >= BLINK_SLOW_MS) {
        ledLastToggle = now;
        setLed(!ledState);
      }
      break;

    case STOP_ANIM:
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
      break;

    case IDLE:
    case STOPPED:
    default:
      setLed(false);
      break;
  }
}

// -------------------- Serial command parser (sin String pesado) --------------------
static char cmdBuf[64];
static uint8_t cmdLen = 0;

static bool readCommandLine(char* out, size_t outSize) {
  while (Serial.available()) {
    char c = (char)Serial.read();
    if (c == '\r') continue;

    if (c == '\n') {
      cmdBuf[cmdLen] = '\0';
      strncpy(out, cmdBuf, outSize - 1);
      out[outSize - 1] = '\0';
      cmdLen = 0;
      return true;
    } else {
      if (cmdLen < sizeof(cmdBuf) - 1) cmdBuf[cmdLen++] = c;
    }
  }
  return false;
}

static void toUpperInPlace(char* s) {
  for (; *s; ++s) *s = (char)toupper((unsigned char)*s);
}

// -------------------- Tu lógica de muestreo (mínimo viable) --------------------
#define ADC_bits 14

const uint8_t numCh  = 5;
const uint8_t nsgnl  = 10; // 5 filas + 5 cols
const uint8_t avgite = 10;

const uint8_t AxPins[2][3] = {
  {33u, 15u, 9u},
  {2u,  6u,  24u}
};
const uint8_t EN_MUX[4] = {16u, 17u, 5u, 3u};

#define DPCS 30u
const uint32_t POTRMAX = 100000;
uint32_t DPRVal = 30000;

uint16_t SDPVals[1][nsgnl] = {0};
int16_t  CLSVals[1][nsgnl] = {0};

// tiempos muestreo
uint16_t sys_fs_ms = 500;
uint16_t smtm_us   = 300;

bool isSamp = false;
uint32_t lastSampleMs = 0;

// contador de muestra (como tu "count" del SD)
static uint32_t sample_id = 0;

// Forward decl
void MUXCh(uint8_t mux1, uint8_t mux2, uint8_t channel);
void MUXDis();
void setResistance(uint32_t rset);

uint16_t DatAvgU16(uint16_t* arr, uint8_t n);
int16_t  DatAvgI16(int16_t* arr, uint8_t n);

// CLS passthrough (mantener estable)
void CLS(uint16_t* adc, int16_t* clsOut, uint8_t n){
  for(uint8_t i=0;i<n;i++) clsOut[i] = (int16_t)adc[i];
}

void reADC(uint8_t apin, uint8_t nrep, uint16_t* buf){
  for(uint8_t i=0;i<nrep;i++) buf[i] = analogRead(apin);
}

void DataTask(){
  uint16_t ADCrds[avgite] = {0};
  int16_t  CLSrds[avgite] = {0};

  for(uint8_t i=0;i<2;i++){
    for(uint8_t j=0;j<numCh;j++){
      uint8_t ix = (i*numCh)+j;

      MUXCh(i, i+2, j);
      delayMicroseconds(smtm_us);

      reADC(A4, avgite, ADCrds);
      MUXDis();

      CLS(ADCrds, CLSrds, avgite);

      SDPVals[0][ix] = DatAvgU16(ADCrds, avgite);
      CLSVals[0][ix] = DatAvgI16(CLSrds, avgite);
    }
  }
}

uint16_t DatAvgU16(uint16_t* arr, uint8_t n){
  uint32_t s=0;
  for(uint8_t i=0;i<n;i++) s += arr[i];
  return (uint16_t)round((float)s/(float)n);
}
int16_t DatAvgI16(int16_t* arr, uint8_t n){
  int32_t s=0;
  for(uint8_t i=0;i<n;i++) s += arr[i];
  return (int16_t)round((float)s/(float)n);
}

// -------------------- STREAMS --------------------
// (1) Antiguo crudo
void SerialStreamRaw(uint32_t tms){
  Serial.print("t=");
  Serial.print(tms);
  Serial.print(",SDP=");
  for(uint8_t i=0;i<nsgnl;i++){
    Serial.print(SDPVals[0][i]);
    if(i<nsgnl-1) Serial.print("|");
  }
  Serial.print(",CLS=");
  for(uint8_t i=0;i<nsgnl;i++){
    Serial.print(CLSVals[0][i]);
    if(i<nsgnl-1) Serial.print("|");
  }
  Serial.println();
}

// (2) NUEVO: JSON por línea (solo en START)
static void SerialStreamJSON(uint32_t tms){
  // Un objeto por línea: fácil json.loads(line)
  // {"id":1,"t_ms":90663,"fs_ms":500,"pot":30000,"SDP":[...],"CLS":[...]}
  Serial.print("{\"id\":");
  Serial.print(sample_id);
  Serial.print(",\"t_ms\":");
  Serial.print(tms);
  Serial.print(",\"fs_ms\":");
  Serial.print(sys_fs_ms);
  Serial.print(",\"pot\":");
  Serial.print(DPRVal);

  Serial.print(",\"SDP\":[");
  for(uint8_t i=0;i<nsgnl;i++){
    Serial.print(SDPVals[0][i]);
    if(i<nsgnl-1) Serial.print(",");
  }
  Serial.print("]");

  Serial.print(",\"CLS\":[");
  for(uint8_t i=0;i<nsgnl;i++){
    Serial.print(CLSVals[0][i]);
    if(i<nsgnl-1) Serial.print(",");
  }
  Serial.print("]}");
  Serial.println();
}

// -------------------- MUX / POT --------------------
void MUXCh(uint8_t mux1, uint8_t mux2, uint8_t channel){
  if((mux1==0 || mux1==1) && (mux2==2 || mux2==3)){
    uint8_t realmux1 = mux1/2;
    uint8_t realmux2 = mux2/2;

    for(uint8_t i=0; i<3; i++){
      bool chstt = (channel>>i)&0x01;
      digitalWrite(AxPins[realmux1][i], chstt);
      digitalWrite(AxPins[realmux2][i], chstt);
    }
    digitalWrite(EN_MUX[mux1], HIGH);
    digitalWrite(EN_MUX[mux2], HIGH);
  }
}
void MUXDis(){
  for(uint8_t i=0;i<4;i++) digitalWrite(EN_MUX[i], LOW);
  for(uint8_t x=0;x<2;x++)
    for(uint8_t i=0;i<3;i++)
      digitalWrite(AxPins[x][i], LOW);
  delayMicroseconds(1700);
}
void setResistance(uint32_t rset){
  uint8_t rbits = (uint8_t)round((float)rset*256.0f/(float)POTRMAX);
  const uint8_t PotADD = 0x11;
  rbits = (rbits<2)?2:((rbits>255)?255:rbits);

  digitalWrite(DPCS, LOW);
  SPI.transfer(PotADD);
  SPI.transfer(rbits);
  digitalWrite(DPCS, HIGH);
}

// -------------------- Commands --------------------
void handleCommand(const char* raw, uint32_t now){
  char cmd[64];
  strncpy(cmd, raw, sizeof(cmd)-1);
  cmd[sizeof(cmd)-1] = '\0';

  while(*cmd == ' ') memmove(cmd, cmd+1, strlen(cmd));
  size_t L = strlen(cmd);
  while(L>0 && (cmd[L-1]==' ')) cmd[--L]='\0';

  char up[64];
  strncpy(up, cmd, sizeof(up)-1);
  up[sizeof(up)-1]='\0';
  toUpperInPlace(up);

  if(strcmp(up,"PING")==0){
    Serial.println("PONG");
    return;
  }
  if(strcmp(up,"STATUS")==0){
    Serial.print("MODE:");
    switch(mode){
      case IDLE: Serial.println("IDLE"); break;
      case SAMPLING: Serial.println("SAMPLING"); break;
      case PAUSED: Serial.println("PAUSED"); break;
      case STOP_ANIM: Serial.println("STOP_ANIM"); break;
      case STOPPED: Serial.println("STOPPED"); break;
    }
    Serial.print("FS_MS:"); Serial.println(sys_fs_ms);
    Serial.print("POT:"); Serial.println(DPRVal);
    return;
  }

  if(strcmp(up,"START")==0){
    isSamp = true;
    mode = SAMPLING;
    ledLastToggle = now;
    setLed(true);
    Serial.println("ACK:START");
    return;
  }
  if(strcmp(up,"PAUSE")==0){
    isSamp = false;
    mode = PAUSED;
    ledLastToggle = now;
    setLed(true);
    Serial.println("ACK:PAUSE");
    return;
  }
  if(strcmp(up,"STOP")==0){
    isSamp = false;
    Serial.println("ACK:STOP");
    enterStopAnimation(now);
    return;
  }

  if(strncmp(up,"FS=",3)==0){
    uint32_t v = (uint32_t)atoi(up+3);
    if(v>=50 && v<=10000) sys_fs_ms = (uint16_t)v;
    Serial.println("ACK:FS");
    return;
  }
  if(strncmp(up,"POT=",4)==0){
    uint32_t v = (uint32_t)atoi(up+4);
    if(v>=500 && v<=POTRMAX) DPRVal = v;
    Serial.println("ACK:POT");
    return;
  }

  Serial.print("ERR:UNKNOWN:");
  Serial.println(cmd);
}

// -------------------- setup / loop --------------------
void setup(){
  pinMode(SYSLED, OUTPUT);
  setLed(false);

  // Boot LED 3s (SIEMPRE debe verse)
  setLed(true);
  delay(BOOT_LED_MS);
  setLed(false);

  pinMode(DPCS, OUTPUT);
  digitalWrite(DPCS, HIGH);

  SPI.begin();

  for(uint8_t x=0;x<2;x++){
    for(uint8_t i=0;i<3;i++){
      pinMode(AxPins[x][i], OUTPUT);
      digitalWrite(AxPins[x][i], LOW);
    }
  }
  for(uint8_t i=0;i<4;i++){
    pinMode(EN_MUX[i], OUTPUT);
    digitalWrite(EN_MUX[i], LOW);
  }

  setResistance(DPRVal);
  analogReadResolution(ADC_bits);

  Serial.begin(115200);
}

void loop(){
  uint32_t now = millis();

  // Detectar conexión real del puerto (DTR)
  bool isOpen = Serial && Serial.dtr();
  if(isOpen && !serialWasOpen){
    serialPulseActive = true;
    serialPulseStart = now;
    Serial.println("NANO33BLE_CTRL:CONNECTED");
  }
  serialWasOpen = isOpen;

  ledUpdate(now);

  if(isOpen){
    char line[64];
    if(readCommandLine(line, sizeof(line))){
      handleCommand(line, now);
    }
  }

  if(isSamp && mode==SAMPLING){
    if(now - lastSampleMs >= sys_fs_ms){
      lastSampleMs = now;

      setResistance(DPRVal);
      DataTask();

      if(isOpen){
        sample_id++;              // <-- nuevo contador
        SerialStreamJSON(now);    // <-- SOLO AQUI usamos el formato nuevo
      }
    }
  }

  static uint32_t lastHB=0;
  if(isOpen && (now-lastHB>=1000)){
    lastHB = now;
    Serial.println("HB");
  }
}
