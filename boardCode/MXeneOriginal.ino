/*
 * @brief         MWNTC/PP TMUX Datalogger
 * @note          Implements a low power system for 
 *                Multiplexing, Reading, Processing
 *                and saving data coming from a 
 *                5x5 MWNTC/PP NTC sensor
 * @version       2.5
 * @creation date 2023-11-02
 * @updated date  2024-02-18
 * @author        by jul10199555
 * @copyright     Copyright (c) 2024
 * 
 * Repo (include the variants.cpp file):
 * https://github.com/jul10199555/Spatial-MWCNT-Reconstruction //(WIP)
 * 
 */

#include <Arduino.h>

#include <ArduinoBLE.h>
#include <NanoBLEFlashPrefs.h>
#include <mbed.h>

#include <SD.h>
#include <Adafruit_SSD1327.h>
#include <SPI.h>

#include <math.h>

//----------------------------------------------------------------------------------------------------------------------
// Flash storing NVm
//----------------------------------------------------------------------------------------------------------------------

NanoBLEFlashPrefs FSRTC;

typedef struct flashStruct{
  uint16_t fsyear;
  uint8_t fsmonth;
  uint8_t fsday;
  uint8_t fshour;
  uint8_t fsmins;
  uint8_t fssecs;
} flashPrefs; 

flashPrefs prefs;

//----------------------------------------------------------------------------------------------------------------------
// BLE Date Time
//----------------------------------------------------------------------------------------------------------------------

typedef struct __attribute__((packed)){
  uint16_t year;
  uint8_t month;
  uint8_t day;
  uint8_t hours;
  uint8_t minutes;
  uint8_t seconds;
} DTT;

union date_time_data{
  struct __attribute__((packed)){
    DTT dateTime;
  };
  uint8_t bytes[sizeof(DTT)];
};

union date_time_data RTD;

//----------------------------------------------------------------------------------------------------------------------
// BLE
//----------------------------------------------------------------------------------------------------------------------
#define MANUFACTURER_DATA (const unsigned char*)  "FI UADY"
#define MANUFACTURER_DATA_LEN                     7
#define BLE_LOCAL_NAME                            "TMUX Logger"
#define BLE_DEVICE_NAME                           "MWNTC Logger V2.5"

#define BLE_UUID_DATE_SERVICE                     "1805"
#define BLE_UUID_DATE_TIME                        "2A08"
#define BLE_UUID_DATE_YEAR                        "2009"
#define BLE_UUID_DATE_MONT                        "2010"
#define BLE_UUID_DATE_DAYS                        "2011"
#define BLE_UUID_DATE_HOUR                        "2012"
#define BLE_UUID_DATE_MINS                        "2013"
#define BLE_UUID_DATE_SECS                        "2014"

#define BLE_UUID_DATA_SERVICE                     "180A"
#define BLE_UUID_DPOT_SETR                        "2020"
#define BLE_UUID_BNCH_SETF                        "2021"
#define BLE_UUID_BNCH_SETC                        "2022"
#define BLE_UUID_BNCH_TCYC                        "2023"
#define BLE_UUID_SDHC_SDID                        "202F"

#define BLE_UUID_SYST_SERVICE                     "181C"
#define BLE_UUID_SYST_STAT                        "2030"
#define BLE_UUID_SYST_DISP                        "2031"
#define BLE_UUID_SYST_FSTM                        "2032"
#define BLE_UUID_SYST_TX1L                        "2033"
#define BLE_UUID_SENS_CALI                        "2034"
#define BLE_UUID_SYST_KILL                        "203F"

// Time
BLEService RTMUX(BLE_UUID_DATE_SERVICE);
BLECharacteristic RTChr(BLE_UUID_DATE_TIME, BLERead | BLEWrite | BLENotify, sizeof RTD.bytes);
BLEWordCharacteristic RTYr(BLE_UUID_DATE_YEAR, BLEWrite);
BLEByteCharacteristic RTMt(BLE_UUID_DATE_MONT, BLEWrite);
BLEByteCharacteristic RTDy(BLE_UUID_DATE_DAYS, BLEWrite);
BLEByteCharacteristic RTHr(BLE_UUID_DATE_HOUR, BLEWrite);
BLEByteCharacteristic RTMn(BLE_UUID_DATE_MINS, BLEWrite);
BLEByteCharacteristic RTSc(BLE_UUID_DATE_SECS, BLEWrite);

// Pot set, Op Amp Value, D+ Value, D- Value, SD ID
BLEService DTMUX(BLE_UUID_DATA_SERVICE);
BLEUnsignedLongCharacteristic PSet(BLE_UUID_DPOT_SETR, BLERead | BLEWrite);
BLEWordCharacteristic FSet(BLE_UUID_BNCH_SETF, BLERead | BLEWrite);
BLEWordCharacteristic CSet(BLE_UUID_BNCH_SETC, BLERead | BLEWrite);
BLEWordCharacteristic TCyc(BLE_UUID_BNCH_TCYC, BLERead);
BLEByteCharacteristic SDFId(BLE_UUID_SDHC_SDID, BLERead);

// System Sample Status, OLED Display, LED control, Sensor Calibration, Kill MCU
BLEService STMUX(BLE_UUID_SYST_SERVICE);
BLEBoolCharacteristic SAMSt(BLE_UUID_SYST_STAT, BLERead | BLEWrite);
BLEByteCharacteristic StDp(BLE_UUID_SYST_DISP, BLERead | BLEWrite);
BLEWordCharacteristic SAMFs(BLE_UUID_SYST_FSTM, BLERead | BLEWrite);
BLEBoolCharacteristic SyL1(BLE_UUID_SYST_TX1L, BLERead | BLEWrite);
BLEByteCharacteristic SCal(BLE_UUID_SENS_CALI, BLERead | BLEWrite);

BLEBoolCharacteristic KllChar(BLE_UUID_SYST_KILL, BLEWrite);

// Characteristic Descriptors
BLEDescriptor RTYDsc("2901", "Year, UINT16(LitEndian)");
BLEDescriptor RTMDsc("2901", "Month, UINT8");
BLEDescriptor RTDDsc("2901", "Day, UINT8");
BLEDescriptor RTHDsc("2901", "Hour, UINT8");
BLEDescriptor RTnDsc("2901", "Minutes, UINT8");
BLEDescriptor RTsDsc("2901", "Seconds, UINT8");

BLEDescriptor PstDsc("2901", "Digital Pot, UINT32(LitEndian)");
BLEDescriptor FstDsc("2901", "Test Force, UINT16(LitEndian)");
BLEDescriptor CstDsc("2901", "Test Cycles, UINT16(LitEndian)");
BLEDescriptor TcyDsc("2901", "Current Touch Cycles, UINT16(LitEndian)");
BLEDescriptor SidDsc("2901", "Actual SD File ID sufix");

BLEDescriptor SmsDsc("2901", "Sampling Status, Byte");
BLEDescriptor SdpDsc("2901", "Display Status, Byte");
BLEDescriptor SfsDsc("2901", "Sampling in ms, UINT32(LitEndian)");
BLEDescriptor SylDsc("2901", "LED Status, Byte");
BLEDescriptor SclDsc("2901", "Sensor Calibration, Byte");
BLEDescriptor KilDsc("2901", "Deep Sleep, Byte");

//----------------------------------------------------------------------------------------------------------------------
// I/O and App Timings
//----------------------------------------------------------------------------------------------------------------------
/*** RTC Timings ***/
#define TIME_UPDATE_INTERVAL 1000
#define FSTM_UPDATE_INTERVAL 60000

/*** System Timings ***/
uint16_t sys_fs_ms = 500, smtm_us = 300;

const uint16_t ms200_dly = 200, ms500_dly = 500, s1_dly = 1000, s5_dly = 5*s1_dly, s10_dly = 10*s1_dly;
const uint32_t m1_dly = 60*s1_dly, m5_dly = 5*m1_dly, m10_dly = 10*m1_dly, m15_dly = 15*m1_dly; // Set delays (milliseconds)

/*** System Timings ***/
uint32_t startTime = 0, act_ms = 0, last_ms = 0;

/*** System Fs Loop ***/
uint32_t act_dpro_ms = 0, last_dpro_ms = 0;

/*** Subsystem Timings ***/
uint32_t rssi_ms = 0, calb_ms = 0; // First Loop timestamp
uint32_t stpt_ms = 0, sgnl_ms = 0;
uint32_t sptl_ms = 0, sdsv_ms = 0;
uint32_t disp_ms = 0, proc_ms = 0; // Last Loop timestamp

/*** Flags ***/
int8_t sgnl_str = 0;
uint8_t CalSt = 0, DispM = 0;

bool isSysAct = false, isblecon = false, isLEDH = false;

bool isSamp = false, is1stIt = true, isLstIt = false;

bool isDspSet = false, isDspCon = false;
bool isSDSet = false, isSDins = false;

//----------------------------------------------------------------------------------------------------------------------
// Sensors & Peripherals
/*
 * TMUX1               *   TMUX2
 * ENI1 -> 16u         *   ENI2 -> 17u
 * A0   -> 33u         *   A0   -> 33u
 * A1   -> 15u         *   A1   -> 15u
 * A2   -> 9u          *   A2   -> 9u
 *                     *
 * A0 - A1 - A2        *   A0 - A1 - A2
 * 0  - 0  - 0 -> F1   *   0  - 0  - 0 -> C1
 * 1  - 0  - 0 -> F2   *   1  - 0  - 0 -> C2
 * 0  - 1  - 0 -> F3   *   0  - 1  - 0 -> C3
 * 1  - 1  - 0 -> F4   *   1  - 1  - 0 -> C4
 * 0  - 0  - 1 -> F5   *   0  - 0  - 1 -> C5
 *                     *
 * TMUX3               *  TMUX4
 * ENO1 -> 5u          *  ENO2 -> 3u
 * A0   -> 2u          *  A0   -> 2u
 * A1   -> 6u          *  A1   -> 6u
 * A2   -> 24u         *  A2   -> 24u
 * A0 - A1 - A2        *  A0 - A1 - A2
 * 0  - 0  - 0 -> F1'  *  0  - 0  - 0 -> C1'
 * 1  - 0  - 0 -> F2'  *  1  - 0  - 0 -> C2'
 * 0  - 1  - 0 -> F3'  *  0  - 1  - 0 -> C3'
 * 1  - 1  - 0 -> F4'  *  1  - 1  - 0 -> C4'
 * 0  - 0  - 1 -> F5'  *  0  - 0  - 1 -> C5'
 * 
*/
//----------------------------------------------------------------------------------------------------------------------
/*** Set LED Pin ***/
#define SYSLED   25u

/*** ADC bits config ***/
#define ADC_bits 14

/*** TMUX1208 ***/
const uint8_t NMUXES = 4; //TOTAL MUXES IN CIRCUIT
const uint8_t numCh = 5; //TOTAL CHANNELS IN USE

const uint8_t AxPins[2][3] = {{33u, 15u, 9u}, //AIN0,AIN1,AIN2
                              {2u, 6u, 24u} //AOUT0,AOUT1,AOUT2
                             };
const uint8_t EN_MUX[4] = {16u, 17u, 5u, 3u}; //ENI1,ENI2,ENO1,ENO2

/*** Digital Pot ***/
#define DPCS 30u  // SPI Slave Select (CS) pin
const uint32_t POTRMAX = 100000; // For 10k, change to 10000
uint32_t DPRVal = 30000; // Current Pot Value in ohms

/*** SD Card ***/
#define SDCS 31u  // SPI  (CS) pin

uint8_t fid = 1;

File DataSD;

/*** SSD1327 OLED Display ***/
#define OLED_CS 23
#define OLED_DC 22
#define OLED_RESET -1
#define SCREEN_WIDTH 128
#define SCREEN_HEIGHT 128

Adafruit_SSD1327 display(SCREEN_WIDTH, SCREEN_HEIGHT, &SPI, OLED_DC, OLED_RESET, OLED_CS);

//----------------------------------------------------------------------------------------------------------------------
// Data management
//----------------------------------------------------------------------------------------------------------------------
/*** ADC known parameters ***/
const uint32_t Vsyst = 3.3e6; //System Voltage
const uint32_t DIVR2 = 220e3; //Known resistance of voltage divider

const uint16_t ADbits = (ADC_bits==14?16384:(ADC_bits==13?8192:(ADC_bits==12?4096:(ADC_bits==11?2048:1024))));
const uint32_t ADbxR2 = ADbits*DIVR2; //220000 ohms * ADC bits
const float adctovol = (Vsyst/ADbits);

/*** Sensor electrodes distribution ***/
const uint8_t nrws = 5, ncls = 5; //Sensor rows & cols
const uint8_t nsgnl = nrws+ncls, nele = nsgnl*2; //# of meas. & # elect.

String rnm[nele] = {"F1","F2","F3","F4","F5",
                    "C1","C2","C3","C4","C5",
                    "F1p","F2p","F3p","F4p","F5p",
                    "C1p","C2p","C3p","C4p","C5p"};

const uint8_t avgite = 10; // Number of readings for filtering
const uint8_t rds2st = 10; // Number of previous readings to store
const uint8_t ConTh = 2; // Value threshold

/*** Readings Management ***/
bool isSetR0 = false, Rsgnd = false;

uint16_t CalIte = 0;

uint16_t TForce = 244, TReps = 100;
uint16_t AForce = 0, TCycle = 0;

//0 Min, 1 Max - By now with ADC Bits
uint16_t ADCR0[2][nsgnl] = {0}, CLSR0[2][nsgnl] = {0};

uint16_t SOAVals[rds2st][nsgnl] = {0};
uint16_t SDPVals[rds2st][nsgnl] = {0}, SDPMaps[rds2st][nsgnl] = {0};
uint16_t SDNVals[rds2st][nsgnl] = {0};

int16_t CLSVals[rds2st][nsgnl] = {0}, CLSMaps[rds2st][nsgnl] = {0};

//By now with ADC Bits
int16_t ADCdBit[rds2st][nsgnl] = {0}, CLSdBit[rds2st][nsgnl] = {0};
int16_t ADCdRR0p[rds2st][nsgnl] = {0}, CLSdRR0p[rds2st][nsgnl] = {0}; 

/*** CLS Parameters ***/
#define TpK 4   // Width of the spread function system
#define AlphI 5 // Alpha*Ident CLS

//test float or long (double=2*float in size)
float S[avgite][avgite] = {0};
float InvxStp[avgite][avgite] = {0};

/*** WOS parameters ***/
const uint8_t WSsz = 3;
const uint8_t WOSttlc = 4;

//Set classes, 0.01<C1<0.5%, 0.5<C2<2%, 2<C3<15%, C4>15% DR/R0%
float MWOS[WOSttlc] = {0.5, 2, 15, 30};

/*** Heatmap vars ***/
// m * n * p -> i * j * k -> row*cols*frme
int16_t htmdADC[nrws][ncls] = {0}, htmdCLS[nrws][ncls] = {0};
int16_t htmdRR0A[nrws][ncls] = {0}, htmdRR0C[nrws][ncls] = {0};
uint8_t htmWOSADC[nrws][ncls] = {0}, htmWOSCLS[nrws][ncls] = {0};

//----------------------------------------------------------------------------------------------------------------------
// Override main.cpp configuration (If serial is needed, override this part)
//----------------------------------------------------------------------------------------------------------------------

int main(void){
  init();
  initVariant();

  //Disabling UART0 (saves 300uA)
  NRF_UART0->TASKS_STOPTX = 1;
  NRF_UART0->TASKS_STOPRX = 1;
  NRF_UART0->ENABLE = UARTE_ENABLE_ENABLE_Disabled;//0;

  //To fully achieve a lower current consumption, this needs to be done
  *(volatile uint32_t *)0x40002FFC = 0; //Power down UARTE0
  *(volatile uint32_t *)0x40002FFC;
  *(volatile uint32_t *)0x40002FFC = 1; //Power on UARTE0 again

  NRF_UARTE0->ENABLE = UARTE_ENABLE_ENABLE_Disabled;                //disable UART
  NRF_UARTE1->ENABLE = UARTE_ENABLE_ENABLE_Disabled;                //disable UART
  //NRF_TWIM1 ->ENABLE = (TWIM_ENABLE_ENABLE_Disabled << TWIM_ENABLE_ENABLE_Pos); //disable TWI Master //Was disabled
  NRF_TWIS1 ->ENABLE = (TWIS_ENABLE_ENABLE_Disabled << TWIS_ENABLE_ENABLE_Pos); //disable TWI Slave
  
  //Disabling interruptions (100uA)
  *(volatile uint32_t *)0x40014000 = 0; //Soft Interrupt 0
  *(volatile uint32_t *)0x40015000 = 0; //Soft Interrupt 1
  *(volatile uint32_t *)0x40016000 = 0; //Soft Interrupt 2
  *(volatile uint32_t *)0x40017000 = 0; //Soft Interrupt 3
  *(volatile uint32_t *)0x40018000 = 0; //Soft Interrupt 4
  *(volatile uint32_t *)0x40019000 = 0; //Soft Interrupt 5

  //Disabling TwoWire port 1
// void disableTWI() {
   NRF_TWI1->TASKS_STOP = 1;
   NRF_TWI1->ENABLE = TWI_ENABLE_ENABLE_Disabled << TWI_ENABLE_ENABLE_Pos;
   NRF_TWI1->INTENCLR = (TWI_INTENCLR_STOPPED_Disabled << TWI_INTENCLR_STOPPED_Pos)|
                           (TWI_INTENCLR_RXDREADY_Disabled << TWI_INTENCLR_RXDREADY_Pos)|
                           (TWI_INTENCLR_TXDSENT_Disabled << TWI_INTENCLR_TXDSENT_Pos)|
                           (TWI_INTENCLR_ERROR_Disabled << TWI_INTENCLR_ERROR_Pos)|
                           (TWI_INTENCLR_BB_Disabled << TWI_INTENCLR_BB_Pos);
// }

  //Disable Cryptocell-310 (doesn't lower current)
  NRF_CRYPTOCELL->ENABLE = 0;

  NRF_TWI0->ENABLE = 0x00000000;
  NRF_TWI1->ENABLE = 0x00000000;

  //Configure nRF BLE tx power
  NRF_RADIO->SHORTS          = 0;
  NRF_RADIO->EVENTS_DISABLED = 0;
  NRF_RADIO->TASKS_DISABLE   = 1;
  while(NRF_RADIO->EVENTS_DISABLED == 0){
      // Do nothing.
  }
  NRF_RADIO->EVENTS_DISABLED = 0;
  
  NRF_RADIO->SHORTS     = RADIO_SHORTS_END_DISABLE_Msk | RADIO_SHORTS_READY_START_Msk | RADIO_SHORTS_DISABLED_TXEN_Msk;;
  NRF_RADIO->TXPOWER    = (RADIO_TXPOWER_TXPOWER_Neg40dBm << RADIO_TXPOWER_TXPOWER_Pos);
  NRF_RADIO->MODE       = (RADIO_MODE_MODE_Ble_1Mbit << RADIO_MODE_MODE_Pos);
//  NRF_RADIO->FREQUENCY  = channel;
  NRF_RADIO->TASKS_TXEN = 1;

  //remove USB CDC feature
  //#if defined(SERIAL_CDC)
  //  PluggableUSBD().begin();
  //  SerialUSB.begin(115200);
  //#endif
  
  setup();

  for(;;){
    loop();
//    if(arduino::serialEventRun) arduino::serialEventRun();
  }
  return 0;
}

void setup(){
  // PIN_SPI_MISO  (12u)
  // PIN_SPI_MOSI  (11u)
  // PIN_SPI_SCK   (13u)
  pinMode(DPCS, OUTPUT); //DPCS
  pinMode(SDCS, OUTPUT); //SDCS
  pinMode(SYSLED, OUTPUT); //LED_PWR
  pinMode(32u, OUTPUT); //PIN_ENABLE_I2C_PULLUP
  pinMode(34u, OUTPUT); //V_EN (PIN NOT DEFINED IN ORIGINAL VERSION, EDIT VARIANTS.CPP)

  //pinMode(14u); //V ANALOG INPUT
  //pinMode(18u); //D+ ANALOG INPUT
  //pinMode(19u); //D- ANALOG INPUT
  
  digitalWrite(DPCS, HIGH); // Deselect the MCP41100T
  digitalWrite(SDCS, HIGH); // Deselect the SDCard
  digitalWrite(SYSLED, LOW); //TURN OFF LED
  digitalWrite(32u, HIGH); // ENABLE_I2C_PULLUP
  digitalWrite(34u, HIGH);  //HIGH TO USE 3V3_2 SUPPLY
  
  // Initialize SPI communication
  SPI.begin();

  //Set as outputs the TMUX "Ax" pins
  for(uint8_t x=0;x<2;x++){
    for(uint8_t AxPin:AxPins[x]){
      pinMode(AxPin, OUTPUT);
      digitalWrite(AxPin, LOW);
    }
  }

  //Set as outputs the TMUX Enable pins
  for(uint8_t EnPin:EN_MUX){
      pinMode(EnPin, OUTPUT);
      digitalWrite(EnPin, LOW);
  }
/*
  if(prefs.fsyear<2023){
    prefs.fsyear = 2023;
    prefs.fsmonth = 11;
    prefs.fsday = 15;
    prefs.fshour = 6;
    prefs.fsmins = 0;
    prefs.fssecs = 0;

    FSRTC.writePrefs(&prefs, sizeof(prefs));

    DTT dateTime = {prefs.fsyear, RTD.dateTime.month, RTD.dateTime.day, RTD.dateTime.hours, RTD.dateTime.minutes, RTD.dateTime.seconds};
    setTime(dateTime);
  }
*/
  int rfs = FSRTC.readPrefs(&prefs, sizeof(prefs));
  if(rfs==FDS_SUCCESS){
    if(prefs.fsyear<2023){
      RTD.dateTime.year = 2024;
      RTD.dateTime.month = 1;
      RTD.dateTime.day = 1;
      RTD.dateTime.hours = 0;
      RTD.dateTime.minutes = 0;
      RTD.dateTime.seconds = 0;
      
      prefs.fsyear = RTD.dateTime.year;
      prefs.fsmonth = RTD.dateTime.month;
      prefs.fsday = RTD.dateTime.day;
      prefs.fshour = RTD.dateTime.hours;
      prefs.fsmins = RTD.dateTime.minutes;
      prefs.fssecs = RTD.dateTime.seconds;
      
      FSRTC.writePrefs(&prefs, sizeof(prefs));
    }

//    DTT dateTime = {RTD.dateTime.year, RTD.dateTime.month, RTD.dateTime.day, RTD.dateTime.hours, RTD.dateTime.minutes, RTD.dateTime.seconds};
    DTT dateTime = {prefs.fsyear, prefs.fsmonth, prefs.fsday, prefs.fshour, prefs.fsmins, prefs.fssecs};
    setTime(dateTime);
  }

  MUXDis(0);
  setResistance(DPRVal);  // Set resistance to 50k ohms

  SpreadFN(TpK, AlphI, avgite); // Generate the spread function just once

  BLESetup();

  analogReadResolution(ADC_bits);

  startTime = millis();
}

void loop(){
  act_ms = millis();
  
  BLRssi();
  timeTask();
  bleTask();

  if(is1stIt && !isDspSet){
    isDspCon = display.begin(0x3D);
    isDspSet = (isDspCon)?true:false;
  }
  
  //Only when isSamp chgs to false
  if(isLstIt){
    //Only if SD was detected prev
    if(isSDins){
      SD.end();
      isSDSet = false;
      isSDins = false;
    }

    isLstIt = false;
  }

  calb_ms = millis();
  
  if(CalSt>0 && !isSamp)
    SysCalib(CalSt);

  act_dpro_ms = millis();
  
  //using sys_fs_ms to write data every given time (def. 1s)
  if((act_dpro_ms-last_dpro_ms)>=sys_fs_ms){

    if(isSamp){
      if(isLEDH)
        digitalWrite(SYSLED, HIGH);

      setResistance(DPRVal);
      
      stpt_ms = millis();
      
      DataTask(0);
  
      sgnl_ms = millis();
  
      SptDet();
  
      sptl_ms = millis();
      
      //If SD wasn't started & 1st Loop, begin SD
      if(!isSDSet && is1stIt)
        isSDins = SD.begin(SDCS);

      //If SD was detected, pass the SD filename
      if(isSDins)
        SDwrt(RTD.dateTime.month, RTD.dateTime.day, fid);

      sdsv_ms = millis();
      
      if(is1stIt)
        is1stIt = false;
    }

    FsTmTask();
       
    last_dpro_ms = act_dpro_ms;
 
    digitalWrite(SYSLED, LOW);
    
    proc_ms = millis();
  }
  
  if(isDspCon){
    if(DispM>0 && isSamp)
      SSDisp(DispM, 0);
    else if(CalSt>0 && !isSamp)
      SSDisp(CalSt, 1);
    else if((DispM>0 && !isSamp) || (CalSt>0 && isSamp))
      SSDisp(DispM, 2);
    else
      SSDisp(0, 0);
  }

  disp_ms = millis();
}

//----------------------------------------------------------------------------------------------------------------------
// BLE Config Functions
//----------------------------------------------------------------------------------------------------------------------

/*** BLE System setup ***/
bool BLESetup(){
  BLE.begin();
  
  //BLE.setTxPower(3); // Set the power level (0 to 7, where 7 is the highest power)** Doesn't work**
  // set advertised local name and service UUID
  BLE.setDeviceName(BLE_DEVICE_NAME);
  BLE.setLocalName(BLE_LOCAL_NAME);
  BLE.setAppearance(0x1800); //Defines the first menu where the device info is shown

  BLE.setAdvertisingInterval(1000); //3s refresh rate of advertising signal (time * 0.625 ms)
  BLE.setConnectionInterval(0x0100, 0x1000);//(0x0006, 0x0320)(0x5DC0, 0xBB80); //hex minimum and maximum connection time in steps of (1.25 ms)

  BLE.setManufacturerData(MANUFACTURER_DATA, MANUFACTURER_DATA_LEN);
  
  BLE.setAdvertisedService(RTMUX);

  //Add Service Descriptors
  RTYr.addDescriptor(RTYDsc);
  RTMt.addDescriptor(RTMDsc);
  RTDy.addDescriptor(RTDDsc);
  RTHr.addDescriptor(RTHDsc);
  RTMn.addDescriptor(RTnDsc);
  RTSc.addDescriptor(RTsDsc);

  //Add Service characteristics
  RTMUX.addCharacteristic(RTChr);
  RTMUX.addCharacteristic(RTYr);
  RTMUX.addCharacteristic(RTMt);
  RTMUX.addCharacteristic(RTDy);
  RTMUX.addCharacteristic(RTHr);
  RTMUX.addCharacteristic(RTMn);
  RTMUX.addCharacteristic(RTSc);

  BLE.setAdvertisedService(DTMUX);
  
  //Add Service Descriptors
  PSet.addDescriptor(PstDsc);
  FSet.addDescriptor(FstDsc);
  CSet.addDescriptor(CstDsc);
  TCyc.addDescriptor(TcyDsc);
  SDFId.addDescriptor(SidDsc);
  
  //Add Service characteristics
  DTMUX.addCharacteristic(PSet);
  DTMUX.addCharacteristic(FSet);
  DTMUX.addCharacteristic(CSet);
  DTMUX.addCharacteristic(TCyc);
  DTMUX.addCharacteristic(SDFId);
  BLE.setAdvertisedService(STMUX);
  
  //Add Service Descriptors
  SAMSt.addDescriptor(SmsDsc);
  StDp.addDescriptor(SdpDsc);
  SAMFs.addDescriptor(SfsDsc);
  SyL1.addDescriptor(SylDsc);
  SCal.addDescriptor(SclDsc);
  KllChar.addDescriptor(KilDsc);
  
  //Add Service characteristics
  STMUX.addCharacteristic(SAMSt);
  STMUX.addCharacteristic(StDp);
  STMUX.addCharacteristic(SAMFs);
  STMUX.addCharacteristic(SyL1);
  STMUX.addCharacteristic(SCal);
  STMUX.addCharacteristic(KllChar);

  // add services
  BLE.addService(RTMUX);
  BLE.addService(DTMUX);
  BLE.addService(STMUX);

  // set the initial value for the characeristics
  RTChr.writeValue(RTD.bytes, sizeof RTD.bytes);
  RTYr.writeValue(RTD.dateTime.year);
  RTMt.writeValue(RTD.dateTime.month);
  RTDy.writeValue(RTD.dateTime.day);
  RTHr.writeValue(RTD.dateTime.hours);
  RTMn.writeValue(RTD.dateTime.minutes);
  RTSc.writeValue(RTD.dateTime.seconds);

  PSet.writeValue(DPRVal);
  FSet.writeValue(TForce);
  CSet.writeValue(TReps);
  TCyc.writeValue(TCycle);
  SDFId.writeValue(fid);
  
  SAMSt.setValue(isSamp);
  StDp.writeValue(DispM);
  SAMFs.writeValue(sys_fs_ms);
  SyL1.setValue(isLEDH);
  SCal.setValue(CalSt);
  
  KllChar.setValue(isSysAct);

  // set BLE event handlers
  BLE.setEventHandler(BLEConnected, BLECon);
  BLE.setEventHandler(BLEDisconnected, BLEDisc);

  // set service and characteristic specific event handlers
  RTChr.setEventHandler(BLEWritten, BLEWrttn);
  RTYr.setEventHandler(BLEWritten, YRWrttn);
  RTMt.setEventHandler(BLEWritten, MTWrttn);
  RTDy.setEventHandler(BLEWritten, DYWrttn);
  RTHr.setEventHandler(BLEWritten, HRWrttn);
  RTMn.setEventHandler(BLEWritten, MNWrttn);
  RTSc.setEventHandler(BLEWritten, SCWrttn);

  PSet.setEventHandler(BLERead, readPot);
  PSet.setEventHandler(BLEWritten, setPot);
  FSet.setEventHandler(BLERead, readFor);
  FSet.setEventHandler(BLEWritten, setFor);
  CSet.setEventHandler(BLERead, readRep);
  CSet.setEventHandler(BLEWritten, setRep);
  TCyc.setEventHandler(BLERead, readCyc);
  SDFId.setEventHandler(BLERead, readFid);
  
  SAMSt.setEventHandler(BLERead, readSam);
  SAMSt.setEventHandler(BLEWritten, setSam);
  StDp.setEventHandler(BLERead, readDsp);
  StDp.setEventHandler(BLEWritten, setDsp);
  SAMFs.setEventHandler(BLERead, readFsm);
  SAMFs.setEventHandler(BLEWritten, setFsm);
  SyL1.setEventHandler(BLERead, readLed);
  SyL1.setEventHandler(BLEWritten, setLed);
  
  SCal.setEventHandler(BLERead, readCal);
  SCal.setEventHandler(BLEWritten, setCal);
  
  KllChar.setEventHandler(BLEWritten, setKll);

  // start advertising
  BLE.advertise();
  
  return true;
}

/*** Update RSSI every certain time ***/
void BLRssi(){
  BLEDevice central = BLE.central();
  if(central && central.connected()){
    isblecon = 1;
    if((act_ms-rssi_ms)>=s10_dly){ //using s10_dly to update BLE RSSI val every 10s
      sgnl_str = BLE.rssi();
      rssi_ms = act_ms;
    }
  }else{
    sgnl_str = 0;
    isblecon = 0;
  }
}

/*** Update BLE Poll every certain time ***/
void bleTask(){
  #define BLE_UPDATE_INTERVAL 10
  static uint32_t previousMillis = 0;

  uint32_t currentMillis = millis();
  if(currentMillis-previousMillis>=BLE_UPDATE_INTERVAL){
    previousMillis = currentMillis;
    BLE.poll();
  }
}

//----------------------------------------------------------------------------------------------------------------------
// Data Acquisition
//----------------------------------------------------------------------------------------------------------------------

/**** n-times ADC Acquisition ****/
void reADC(uint8_t apin, uint8_t nrep, uint16_t ADCbuf[nsgnl]){
  for(uint8_t i=0; i<nrep; i++)
    ADCbuf[i] = analogRead(apin);
}

/**** Obtain ADC Values, Store it and convert it to R ****/
void DataTask(uint8_t Cmode){
  uint8_t i, j, ixnpj;
  uint16_t ADCrds[nsgnl] = {0};
  int16_t CLSrds[nsgnl] = {0};
  
  if(!Cmode){
    for(i=(rds2st-1); i>0; i--){
      for(j=0; j<nsgnl; j++){
        SOAVals[i][j] = SOAVals[i-1][j];
        SDPVals[i][j] = SDPVals[i-1][j];
        CLSVals[i][j] = CLSVals[i-1][j];
        SDNVals[i][j] = SDNVals[i-1][j];
        
        ADCdBit[i][j] = ADCdBit[i-1][j];
        ADCdRR0p[i][j] = ADCdRR0p[i-1][j];
        
        CLSdBit[i][j] = CLSdBit[i-1][j];
        CLSdRR0p[i][j] = CLSdRR0p[i-1][j];
      }
    }
  }
  
  for(i=0; i<2; i++){ //WE JUST HAVE 2 PAIRS OF MUXES
    for(j=0; j<numCh; j++){ //WE JUST USE 5 CHANNELS
      ixnpj = (i*numCh)+j;
      
      // SET TMUXes AND CHANNELs
      MUXCh(i, i+2, j);
      
      delayMicroseconds(smtm_us);// SLOW THINGS FOR A BIT TO MEASURE EACH PIN

      reADC(A4, avgite, ADCrds);
      
      if(!Cmode){
        SOAVals[0][ixnpj] = analogRead(A0); //RAWOpAmp
        SDNVals[0][ixnpj] = analogRead(A5); //RAWD-
      }
      
      // DISELECT TMUXes
      MUXDis(0);
    
      CLS(ADCrds, CLSrds);
    
      SDPVals[0][ixnpj] = DatAvg(ADCrds, avgite); //RAWD+
      CLSVals[0][ixnpj] = DatAvg(CLSrds, avgite); //CLSD+
      
      if(CalIte){
        SDPMaps[0][ixnpj] = map(SDPVals[0][ixnpj], ADCR0[1][ixnpj], ADCR0[0][ixnpj], 100, 0);
        CLSMaps[0][ixnpj] = map(CLSVals[0][ixnpj], CLSR0[1][ixnpj], CLSR0[0][ixnpj], 100, 0);
      }
    }
  }
}

//----------------------------------------------------------------------------------------------------------------------
// Data Processing
//----------------------------------------------------------------------------------------------------------------------

/**** Dynamic dR/R0 Algorithm ****/
//void DyndRR0(){

//}

/**** Calculate dR/R0 Values ****/
int16_t dRR0(uint16_t ActVal, uint16_t InitVal, bool iSgnd){
  int16_t dVal = (iSgnd)?diffs(ActVal, InitVal):udiffs(ActVal, InitVal);
  InitVal = (InitVal==0)?1:InitVal;

  return round((dVal/InitVal)*100);
}

/**** n-times average/CLS of uint ADC ****/
uint16_t DatAvg(uint16_t ArrDat[avgite], uint8_t nrep){
  uint32_t DataSum = 0;
  uint8_t i;
  
  for(i=0; i<nrep; i++)
    DataSum += ArrDat[i];

  return round(DataSum/nrep);
}

/**** n-times average/CLS of the ADC ****/
int16_t DatAvg(int16_t ArrDat[avgite], uint8_t nrep){
  int32_t DataSum = 0;
  uint8_t i;

  for(i=0; i<nrep; i++)
    DataSum += ArrDat[i];

  return round(DataSum/nrep);
}

/**** Constrained Least-Squares Algorithm ****/
void CLS(uint16_t ADCdat[avgite], int16_t CLSD[avgite]){
  uint8_t i, j, nrep = sizeof(ADCdat);
  float bufs;
  
  // m * n * p -> i * j * k -> row*cols*frme
  for(i=0; i<nrep; i++){
    bufs = 0;
    for(j=0; j<nrep; j++)
      bufs += InvxStp[i][j]*ADCdat[j];
    CLSD[i] = round(bufs);
  }
}

/**** Signal Diff Signed ****/
int16_t diffs(uint32_t A, uint32_t P){
  int16_t diff = P-A;
  return diff;
}

/**** Signal Diff Unsigned ****/
uint16_t udiffs(uint32_t A, uint32_t P){
  int16_t diff = P-A;
  if(diff<0)
    diff = A-P;
  return diff;
}

/**** Spatial touch detection Algorithm ****/
void SptDet(){
  uint8_t i, j;
  // Delta calculations
  for(i=0; i<nsgnl; i++){
    ADCdBit[0][i] = (Rsgnd)?diffs(SDPVals[0][i], SDPVals[1][i]):udiffs(SDPVals[0][i], SDPVals[1][i]);
    CLSdBit[0][i] = (Rsgnd)?diffs(CLSVals[0][i], CLSVals[1][i]):udiffs(CLSVals[0][i], CLSVals[1][i]);
    
    // XXXVals[] 0 Min, 1 Max - By now with ADC Bits
    ADCdRR0p[0][i] = dRR0(SDPVals[0][i], ADCR0[0][i], Rsgnd);
    CLSdRR0p[0][i] = dRR0(CLSVals[0][i], CLSR0[0][i], Rsgnd);
  }
  
  // - m * n -> i * j -> row*cols
  for(i=0;i<nrws;i++){
    for(j=0;j<ncls;j++){
      htmdADC[i][j] = round((ADCdBit[0][i]+ADCdBit[0][j+ncls])/2);
      htmdCLS[i][j] = round((CLSdBit[0][i]+CLSdBit[0][j+ncls])/2);
      
      htmdRR0A[i][j] = round((ADCdRR0p[0][i]+ADCdRR0p[0][j+ncls])/2);
      htmdRR0C[i][j] = round((CLSdRR0p[0][i]+CLSdRR0p[0][j+ncls])/2);

      htmWOSADC[i][j] = WOS(i, j, WSsz, 0);
      htmWOSCLS[i][j] = WOS(i, j, WSsz, 1);
    }
  }
}

/**** WOS Clasificator Algorithm ****/
uint8_t WOS(uint8_t mrow, uint8_t mcol, uint8_t dpth, uint8_t wvar){
  uint8_t i, j;
  uint8_t wsz = WSsz, rho_id = 0, WOSD = 1;

  int16_t wbuf[wsz];
  
  float dzet = 0, ei = 0, rho_min = 0.0;
  float dti[wsz] = {0.0}, rho[WOSttlc] = {0.0};

  // Form the array
  for(i=0; i<dpth; i++){
    if(wvar==0)
      wbuf[i] = round((ADCdBit[i][mrow]+ADCdBit[i][mcol+ncls])/2);
    else
      wbuf[i] = round((CLSdBit[i][mrow]+CLSdBit[i][mcol+ncls])/2);
  }

  dzet = getMdn(wbuf, wsz);

  for(i=0; i<wsz; i++){
    dti[i] = abs(wbuf[i]-dzet);
    ei += dti[i]*dti[i];
  }

  for(i=0;i<WOSttlc;i++){
    rho[i] = abs(ei-MWOS[i]);
    
    if(!i || rho[i]<rho_min){
      rho_id = i;
      rho_min = rho[i];
    }
  }
  return rho_id;
}

float getMdn(int16_t arrvls[WSsz], uint8_t asz){
  uint8_t i, j;
  int16_t tmp = 0;

  // Sort the array
  for(i=0; i<asz-1; i++){
    for(j=0; j<asz-i-1; j++){
      if(arrvls[j]>arrvls[j+1]){
        tmp =  arrvls[j];
        arrvls[j] = arrvls[j+1];
        arrvls[j+1] = tmp;
      }
    }
  }

  // Calculate median
  // If the size is even, return the average of the middle two elements
  // If the size is odd, return the middle element
  if(asz%2==0)
    return(arrvls[asz/2-1]+arrvls[asz/2])/2.0;
  else
    return arrvls[asz/2];
}

/**** Toeplitz, inverse and matrix operations ****/
void SpreadFN(uint8_t TpW, uint8_t AlphMI, uint8_t N){
  int8_t i, j, k; //MUST BE SIGNED INT
  float sum, pifk2, fk2 = floor(TpW/2);
  
  // Initialize local matrices to zero
  float Stp[N][N] = {0}, StpxS[N][N] = {0}, StxSAlp[N][N] = {0};
  float L[N][N] = {0}, U[N][N] = {0}, B[N][N] = {0};
  float InvStSAlp[N][N] = {0};

  /* Toeplitz */
  //fill the first row of the matrix with given values
  S[0][0] = 1;
  for(j=1; j<=(2*fk2); j++){
    pifk2 = PI*j/fk2;
    S[0][j] = abs(sin(pifk2)/pifk2);
  }

  //fill the rest of the matrix with values from the first row
  for(i=1; i<N; i++){
    for(j=0; j<N; j++)
      S[i][j] = (j==0)?S[j][i]:S[i-1][j-1]; // swap row and column then copy the value, if not copy the previous row and column value
  }

  ////Transpose Toeplitz matrix ¿necesary?
  for(i=0; i<N; i++){
    for(j=0; j<N; j++)
        Stp[i][j] = S[j][i];
  }
  
  /* PreInverse */
  //Multi purpose for (Ident N-size matrix, alpha escalation and pre-Inverse Matrix Multiplication)
  for(i=0; i<N; i++){
    for(j=0; j<N; j++){
      StpxS[i][j] = 0;

      for(k=0; k<N; k++)
        StpxS[i][j] += Stp[i][k]*S[k][j]; //Multp-addition Algorithm

      StxSAlp[i][j] = (i==j)?StpxS[i][j]+(AlphMI*1):StpxS[i][j]; //S'*S+Alpha*Ident
    }
  }

  /* LU decomp */
  for(i=0; i<N; i++){
    // Calculate U(i,j)
    for(j=i; j<N; j++){
      sum = 0;

      for(k=0; k<i; k++)
        sum += L[i][k]*U[k][j];

      U[i][j] = StxSAlp[i][j]-sum;
    }

    // Calculate L(i,j)
    for(j=i+1; j<N; j++){
      sum = 0;

      for(k=0; k<i; k++)
        sum += L[j][k]*U[k][i];

      L[j][i] = (StxSAlp[j][i]-sum)/U[i][i];
    }

    // Set L(i,i) to 1
    L[i][i] = 1;
  }

  // Initialize the identity matrix
  for(i=0; i<N; i++)
      B[i][i] = 1;

  // Solve L*Y = B for Y
  for(i=0; i<N; i++){
    for(j=0; j<N; j++){
      sum = 0;

      for(k=0; k<i; k++)
        sum += L[i][k]*B[k][j];

      B[i][j] = (i==j)?1:0;
      B[i][j] -= sum;
    }
  }
  
  // Solve U*X = Y for X
  for(i=N-1; i>=0; i--){
    for(j=0; j<N; j++){
      sum = 0;

      for(k=i+1; k<N; k++)
        sum += U[i][k]*InvStSAlp[k][j];

      InvStSAlp[i][j] = B[i][j]-sum;
      InvStSAlp[i][j] /= U[i][i];
    }
  }

  //Multiply the generated inverse * S'
  for(i=0; i<N; i++){
    for(j=0; j<N; j++){
      InvxStp[i][j] = 0;

      for(k=0; k<N; k++)
        InvxStp[i][j] += InvStSAlp[i][k]*Stp[k][j]; //Multp-addition Algorithm
    }
  }
}

//----------------------------------------------------------------------------------------------------------------------
// Peripherals Funcs
//----------------------------------------------------------------------------------------------------------------------

/*** Enables a channel on a pair of TMUXes ***/
void MUXCh(uint8_t mux1, uint8_t mux2, uint8_t channel){
  if((mux1==0 || mux1==1) && (mux2==2 || mux2==3)){ //Prevent turning on muxes of same type
    uint8_t realmux1 = floor(mux1/2); //Because of the 2x3 array we store the MUX Ens
    uint8_t realmux2 = floor(mux2/2); //Because of the 2x3 array we store the MUX Ens
  
    for(uint8_t i=0; i<3; i++){
      bool chstt = (channel>>i)&0x01;
      digitalWrite(AxPins[realmux1][i], chstt); // Set the control pins to select the desired channel
      digitalWrite(AxPins[realmux2][i], chstt); // Set the control pins to select the desired channel
    }
    digitalWrite(EN_MUX[mux1], HIGH); // Enable the first selected multiplexer
    digitalWrite(EN_MUX[mux2], HIGH); // Enable the second selected multiplexer
  }
}

/*** Disable n-TMUXes ***/
void MUXDis(uint8_t MxSelctd){
  if(MxSelctd && MxSelctd<5)
      digitalWrite(MxSelctd, LOW);
  else{
    for(uint8_t EnPin:EN_MUX)
      digitalWrite(EnPin, LOW);
    for(uint8_t x=0;x<2;x++)
      for(uint8_t AxPin:AxPins[x])
        digitalWrite(AxPin, LOW);
  }
  delayMicroseconds(1700); //1300 us
}

/*** Set Pot resistance ***/
void setResistance(uint32_t rset){
  uint8_t rbits = round(rset*256/POTRMAX); //Convert desired resistance to 8bits dR/dt 390ohm

  const uint8_t PotADD = 0x11;
  rbits = (rbits<2)?2:((rbits>255)?255:rbits); //Avoid low resistances, DP can die x.x
  digitalWrite(DPCS, LOW); // Select the MCP41100T

  // Send command to set the resistance value
  SPI.transfer(PotADD);   // Command byte to set resistance
  SPI.transfer(rbits);    // Send resistance value in 8bits

  digitalWrite(DPCS, HIGH); // Deselect the MCP41100T
}

/**** Display Menu sections ****/
void SSDisp(uint8_t M, uint8_t SSMode){
  static uint16_t TLNGT = 0, TSTDP = 0, TDISP = 0;

  if(!SSMode && M>0){
    switch(M){
      case 1 :  
                TLNGT = (udiffs(sdsv_ms, stpt_ms)<10?TLNGT:udiffs(sdsv_ms, stpt_ms));
                TSTDP = (udiffs(stpt_ms, act_dpro_ms)<1?TSTDP:udiffs(stpt_ms, act_dpro_ms));
                TDISP = (udiffs(disp_ms, proc_ms)<1?TDISP:udiffs(disp_ms, proc_ms));
                
                display.clearDisplay();

                display.setRotation(0);
                display.setTextSize(1);
                display.setTextColor(SSD1327_WHITE);

                SSDCLOK(0,0);
                display.println("MCU Tms! @ Fs: "+String(sys_fs_ms)+" ms");
                display.println("--------------------");
                display.println("Sys START: "+String(startTime)+" ms");
                display.println("Set BT&TS: "+String(udiffs(calb_ms, act_ms))+" ms");
                display.println("Sen CALIB: "+String(udiffs(act_dpro_ms, calb_ms))+" ms");
                
                display.println("Cyc LNGHT: "+String(TLNGT)+" ms");
                display.println("S:"+String(act_dpro_ms)+",F:"+String(proc_ms));
                
                display.println("Cyc SETDP: "+String(TSTDP)+" ms");
                display.println("Cyc ADCRD: "+String(udiffs(sgnl_ms, stpt_ms))+" ms");
                display.println("Cyc SPTDT: "+String(udiffs(sptl_ms, sgnl_ms))+" ms");
                display.println("Cyc SDWRT: "+String(udiffs(sdsv_ms, sptl_ms))+" ms");
                display.println("Cyc CLOSE: "+String(udiffs(proc_ms, sdsv_ms))+" ms");
                
                display.println("Dsp SSD13: "+String(TDISP)+" ms");
                
                display.display();
         break;
      case 2 :  display.clearDisplay();
                SSDMe2("System Flags!");
                display.display();
         break;
      case 3 :  display.clearDisplay();
                SSDlst(ADCR0[0], 0, "ADC Initial Values!", "Pair   ADC Value");
                display.display();
         break;
      case 4 :  display.clearDisplay();
                SSDlst(CLSR0[0], 0, "CLS Initial Values!", "Pair   AD-CLS Value");
                display.display();
         break;
      case 5 :  display.clearDisplay();
                SSDlst(SOAVals[0], 0, "OpAm RAW R="+String(round(DPRVal/1000))+"K", "Pair   ADC Value");
                display.display();
         break;
      case 6 :  display.clearDisplay();
                SSDlst(SDPVals[0], 0, "D+ RAW Values!", "Pair   ADC Value"); //SDPVals
                display.display();
         break;
      case 7 :  display.clearDisplay();
                SSDlst(SDPMaps[0], 0, "D+ Mapped RAW Values!", "Pair   ADC Value"); //SDPVals
                display.display();
         break;
      case 8 :  display.clearDisplay();
                SSDlst(SDNVals[0], 0, "D- RAW Values!", "Pair   ADC Value");
                display.display();
         break;
      case 9 :  display.clearDisplay();
                SSDlst(CLSVals[0], 0, "CLS RAW Values!", "Pair   AD-CLS Value"); //CLSVals
                display.display();
         break;
      case 10 :  display.clearDisplay();
                SSDlst(CLSMaps[0], 0, "CLS Mapped RAW Values!", "Pair   AD-CLS Value"); //CLSVals
                display.display();
         break;
      case 11 :  display.clearDisplay();
                SSDlst(SDPVals[0], 1, "ADC R Values!", "Pair   Resistance");
                display.display();
         break;
      case 12 :  display.clearDisplay();
                SSDlst(CLSVals[0], 1, "CLS R Values!", "Pair   Resistance");
                display.display();
         break;
      case 13 :  display.clearDisplay();
                SSDlst(ADCdBit[0], 0, "ADC dADC Values!", "Pair    Channel");
                display.display();
         break;
      case 14 :  display.clearDisplay();
                SSDlst(CLSdBit[0], 0, "CLS dADC Values!", "Pair    Channel");
                display.display();
        break;
      case 15 :  display.clearDisplay();
                SSDlst(ADCdRR0p[0], 0, "ADC dA/A0% Values!", "Pair    Channel");
                display.display();
        break;
      case 16 :  display.clearDisplay();
                SSDlst(CLSdRR0p[0], 0, "CLS dA/A0% Values!", "Pair    Channel");
                display.display();
        break;
      case 17 :  display.clearDisplay();
                SSDMTX(htmdADC, nrws);
                display.display();
         break;
      case 18 :  display.clearDisplay();
                SSDMTX(htmdCLS, nrws);
                display.display();
         break;
      case 19 :  display.clearDisplay();
                SSDMTX(htmdRR0A, nrws);
                display.display();
         break;
      case 20 :  display.clearDisplay();
                SSDMTX(htmdRR0C, nrws);
                display.display();
         break;
      case 21 :  display.clearDisplay();
                SSDMTX(htmWOSADC, nrws);
                display.display();
        break;
      case 22 :  display.clearDisplay();
                SSDMTX(htmWOSCLS, nrws);
                display.display();
        break;
      case 23 : display.clearDisplay();
                SSDhtm(htmdADC, nrws);
                display.display();
         break;
      case 24 : display.clearDisplay();
                SSDhtm(htmdCLS, nrws);
                display.display();
         break;
      case 25 : display.clearDisplay();
                SSDhtm(htmdRR0A, nrws);
                display.display();
         break;
      case 26 : display.clearDisplay();
                SSDhtm(htmdRR0C, nrws);
                display.display();
         break;
      case 27 : display.clearDisplay();
                SSDhtm(htmWOSADC, nrws);
                display.display();
         break;
      case 28 : display.clearDisplay();
                SSDhtm(htmWOSCLS, nrws);
                display.display();
         break;
      case 29 : display.clearDisplay();
                // - m * n -> i * j -> row*cols
                SSDPlot(SDPVals, 3, 4);
                //SSDPlot(CLSVals, 3, 4);
                display.display();
         break;
    }
  }else if(SSMode==1 && M>0){
    switch(M){
      case 1 :  display.clearDisplay();

                display.setRotation(0);
                display.setTextSize(1);
                display.setTextColor(SSD1327_WHITE);

                SSDCLOK(0,0);
                display.println("MCU Timings!");
                display.println("Sys START: "+String(startTime)+" ms");
                display.println("--------------------");
                display.println("Cyc LNGHT: "+String(udiffs(millis(), calb_ms))+" ms");
                display.println("--------------------");
                display.println("Cal ITERS: "+String(CalIte));
                display.println("Cyc CALIB: "+String(udiffs(act_dpro_ms, calb_ms))+" ms");

                display.display();
         break;
      case 2 :  display.clearDisplay();
                SSDlst(ADCR0[0], 0, "ADC MAX R Values!", "Pair   ADC Value");
                display.display();
         break;
      case 3 :  display.clearDisplay();
                SSDlst(CLSR0[0], 0, "CLS MAX R Values!", "Pair   AD-CLS Value");
                display.display();
         break;
      case 4 :  display.clearDisplay();
                SSDlst(ADCR0[1], 0, "ADC MIN R Values!", "Pair   ADC Value");
                display.display();
         break;
      case 5 :  display.clearDisplay();
                SSDlst(CLSR0[1], 0, "CLS MIN R Values!", "Pair   AD-CLS Value");
                display.display();
         break;
    }
  }else if(SSMode==2 && M>0){
    display.clearDisplay();
    SSDMe2("System Idle!");
    display.display();
  }else{
    display.clearDisplay();
    display.display();
    if(isDspSet){
      isDspCon = false;
      isDspSet = false;
    }
  }
}

void SSDMe2(String mmsg){
  fds_stat_t stats;
  fds_stat(&stats);
  
  display.setRotation(0);
  display.setTextSize(1);
  display.setTextColor(SSD1327_WHITE);

  SSDCLOK(0,0);
  display.println(mmsg);
  display.println("--------------------");
  display.print("Sys LED: ");
  display.println((isLEDH)?"Yes":"No");
  display.print("SD Ins: ");
  display.print((isSDins)?"Yes":"No");
  display.println(", FSufx: "+formNum(fid));
  display.println("R DPot: "+String(DPRVal));
  display.println("F Set: "+String(TForce/100)+" N, ");
  display.println("F Apl: "+String(AForce/100)+" N");
  display.print("C Set: "+String(TReps)+", ");
  display.println("C Act: "+String(TCycle));
  display.println("--------------------");
  display.println("FS Avlbl: "+String(stats.pages_available));
  display.println("Open: "+String(stats.open_records)+", Vald: "+String(stats.valid_records));
  display.println("Drty: "+String(stats.dirty_records)+", Corr: "+String(stats.corruption));
}

void SSDlst(int16_t lstvals[nsgnl], uint8_t vfrmt, String wmsg, String dmsg){
  uint8_t lstsz = nsgnl;
  
  display.setRotation(0);
  display.setTextSize(1);
  display.setTextColor(SSD1327_WHITE);
  
  SSDCLOK(0,0);
  display.println(wmsg);
  display.println("--------------------");
  display.println(dmsg);

  for(uint8_t i=0;i<lstsz;i++){
    display.print(rnm[i]+"-"+rnm[i+lstsz]+": "+String((vfrmt==0)?lstvals[i]:ADC2R(lstvals[i])));
    display.println((vfrmt==0)?"":" Ohms");
  }
}

void SSDlst(uint16_t lstvals[nsgnl], uint8_t vfrmt, String wmsg, String dmsg){
  uint8_t lstsz = nsgnl;
  
  display.setRotation(0);
  display.setTextSize(1);
  display.setTextColor(SSD1327_WHITE);
  
  SSDCLOK(0,0);
  display.println(wmsg);
  display.println("--------------------");
  display.println(dmsg);

  for(uint8_t i=0;i<lstsz;i++){
    display.print(rnm[i]+"-"+rnm[i+lstsz]+": "+String((vfrmt==0)?lstvals[i]:ADC2R(lstvals[i])));
    display.println((vfrmt==0)?"":" Ohms");
  }
}

void SSDMTX(int16_t mtxvals[nrws][ncls], uint8_t mxn){
  uint8_t i, j;
  display.setRotation(0);
  display.setTextSize(1);
  display.setTextColor(SSD1327_WHITE);
  
  SSDCLOK(0,0);
  for(i=0;i<mxn;i++){
    display.setCursor(0, 30+i*20);//cols,rows
    display.print(rnm[i]); //rows
    display.setCursor(20+i*20, 10);//cols,rows
    display.print(rnm[mxn+i]); //cols
  }

  for(i=0;i<mxn;i++){
    for(j=0;j<mxn;j++){
      display.setCursor(20+j*20, 30+i*20);
      display.print(mtxvals[i][j]);
    }
  }
}

void SSDMTX(uint8_t mtxvals[nrws][ncls], uint8_t mxn){
  uint8_t i, j;
  display.setRotation(0);
  display.setTextSize(1);
  display.setTextColor(SSD1327_WHITE);
  
  SSDCLOK(0,0);
  for(i=0;i<mxn;i++){
    display.setCursor(0, 30+i*20);//cols,rows
    display.print(rnm[i]); //rows
    display.setCursor(20+i*20, 10);//cols,rows
    display.print(rnm[mxn+i]); //cols
  }

  for(i=0;i<mxn;i++){
    for(j=0;j<mxn;j++){
      display.setCursor(20+j*20, 30+i*20);
      display.print(mtxvals[i][j]);
    }
  }
}

void SSDhtm(int16_t htmvals[nrws][ncls], uint8_t mxn){
  uint8_t i, j;
  for(i=0;i<mxn;i++){
    for(j=0;j<mxn;j++){
      display.drawCircle(i*SCREEN_WIDTH/mxn, j*SCREEN_HEIGHT/mxn, 
                         htmvals[i][j]/10, SSD1327_WHITE);
    }
  }
  SSDGrid(mxn, mxn);
}

void SSDhtm(uint8_t htmvals[nrws][ncls], uint8_t mxn){
  uint8_t i, j;
  for(i=0;i<mxn;i++){
    for(j=0;j<mxn;j++){
      display.drawCircle(i*SCREEN_WIDTH/mxn, j*SCREEN_HEIGHT/mxn, 
                         htmvals[i][j]/10, SSD1327_WHITE);
    }
  }
  SSDGrid(mxn, mxn);
}

// - m * n -> i * j -> row*cols
void SSDPlot(uint16_t pltvals[rds2st][nsgnl], uint8_t xdiv, uint8_t ydiv){
  uint8_t i, j, x, x1, x2, y, y1, y2;
  // Calculate the width and height of each cell
  uint8_t cellWidth = SCREEN_WIDTH/nsgnl;
  uint8_t cellHeight = SCREEN_HEIGHT/rds2st;

  // Plot sensor readings using lines
  for(i=0; i<rds2st; i++){
    for(j=0; j<nsgnl-1; j++){
      x1 = j*cellWidth;
      y1 = SCREEN_HEIGHT-map(pltvals[i][j], 0, ADbits, 0, SCREEN_HEIGHT);
      x2 = (j+1)*cellWidth;
      y2 = SCREEN_HEIGHT-map(pltvals[i][j+1], 0, ADbits, 0, SCREEN_HEIGHT);

      // Draw line between consecutive data points
      display.drawLine(x1, y1, x2, y2, SSD1327_WHITE);
    }
  }
  
  SSDGrid(xdiv, ydiv);
  
  // Print sensor index at the bottom
  for(j=0; j<nsgnl; j++){
    x = j*cellWidth+2;
    display.setTextSize(1);
    display.setTextColor(SSD1327_WHITE);
    display.setCursor(x, SCREEN_HEIGHT-8);
    display.print(j);
  }
}

void SSDCLOK(uint8_t x, uint8_t y){
  display.setCursor(y,x);
  display.println(String(RTD.dateTime.year)+"/"+formNum(RTD.dateTime.month)+"/"+formNum(RTD.dateTime.day)+" "+String(RTD.dateTime.hours)+":"+formNum(RTD.dateTime.minutes)+":"+formNum(RTD.dateTime.seconds));
}

void SSDGrid(uint8_t rw, uint8_t cl){
  uint8_t i, j;
  
  uint8_t cellHeight = SCREEN_HEIGHT/rw;
  uint8_t cellWidth = SCREEN_WIDTH/cl;

  // Draw the grid lines
  for(i=1; i<cl; i++){
    uint8_t x = i*cellWidth;
    display.drawFastVLine(x, 0, SCREEN_HEIGHT, SSD1327_WHITE);
  }
  
  for(i=1; i<rw; i++){
    uint8_t y = i*cellHeight;
    display.drawFastHLine(0, y, SCREEN_WIDTH, SSD1327_WHITE);
  }
/*
  // Add labels on intersections
  for(i=0; i<rwcl; i++){
    for(j=0; j<rwcl; j++){
      uint8_t x = i*cellWidth+cellWidth/2;
      uint8_t y = j*cellHeight+cellHeight/2;
      char label[3]; // Assuming labels are two characters plus null terminator
      snprintf(label, sizeof(label), "%d,%d", i, j);
      display.setCursor(x-10, y-5);
      display.print(label);
    }
  }
 */
}

/*** SD Write ***/
void SDwrt(uint8_t fmnth, uint8_t fday, uint8_t fnum){
  uint8_t i;
  
  static uint8_t lfmnth, lfday;
  static uint32_t count = 1;
  
  String extn = ".txt";
  String fname = formNum(fmnth)+"-"+formNum(fday)+"-"+formNum(fnum)+extn;
  
  if(fmnth!=lfmnth || fday!=lfday){
    lfmnth = fmnth;
    lfday = fday;
    fnum = 1;
    isSDSet = false;
  }
  
  if(is1stIt || !isSDSet){
    while(SD.exists(fname)){
      fnum++;
      fname = formNum(fmnth)+"-"+formNum(fday)+"-"+formNum(fnum)+extn;
    }
    
    count = 1;
    fid = fnum;
    isSDSet = true;
  }

  //------- Write SD file --------
  DataSD = SD.open(fname, FILE_WRITE);

  if(count==1){
    DataSD.println("Records of MWCNT/PP sensor using TMUX1208.");
    DataSD.print("Test Number "+formNum(fnum)+", for a ");
    DataSD.print(String(TReps)+" cycles of "+String(TForce/100)+" N, from");
    DataSD.print(String(RTD.dateTime.year)+"/"+formNum(RTD.dateTime.month)+"/"+formNum(RTD.dateTime.day));
    DataSD.println(", with a "+String(ADC_bits)+"-bit ADC.");

    DataSD.print("ID, Time_Cyc_S, Time_ADC_F, Time_POS_F, Time_SDW_F, Time_PRC_F, ");
    DataSD.print("date, time, BLECon, RSSI, Dig Pot, ");
    DataSD.println("RF1D+, RF2D+, RF3D+, RF4D+, RF5D+, RC1D+, RC2D+, RC3D+, RC4D+, RC5D+");

    DataSD.print("id,ms,ms,ms,ms,ms,YYYY/MM/DD,hh:mm:ss,BLE,dbm,Ohms,");
    DataSD.println("Ohms,Ohms,Ohms,Ohms,Ohms,Ohms,Ohms,Ohms,Ohms,Ohms");
  }

  DataSD.print(String(count)+",");
  DataSD.print(String(act_dpro_ms)+",");
  DataSD.print(String(sgnl_ms)+","+String(sptl_ms)+",");
  DataSD.print(String(sdsv_ms)+","+String(proc_ms)+",");
  DataSD.print(String(RTD.dateTime.year)+"/"+formNum(RTD.dateTime.month)+"/"+formNum(RTD.dateTime.day)+",");
  DataSD.print(formNum(RTD.dateTime.hours)+":"+formNum(RTD.dateTime.minutes)+":"+formNum(RTD.dateTime.seconds)+",");
  DataSD.print(String((isblecon?1:0))+","+String(sgnl_str)+","+String(DPRVal)+",");

  for(i=0; i<nsgnl; i++){
    DataSD.print(ADC2R(SDPVals[0][i]));
    if(i<(nsgnl-1))
      DataSD.print(","); // Add a comma between vals
  }

  DataSD.println(); // Add a newline
  DataSD.close();

  count++;
}

//----------------------------------------------------------------------------------------------------------------------
// Data format
//----------------------------------------------------------------------------------------------------------------------

/**** ADC to Resistance ****/
// Vo = (R2*Vin)/(R1+R2)
//Using Volts
// R1 = (R2*(Vin-Vout))/Vout
// R1 = (Vin*R2/Vo)-R2
//Using bits
// R1 = (ADbits*R2/ADC)-R2
uint32_t ADC2R(uint16_t B){
  uint32_t Rohm = (ADbxR2/B)-DIVR2;
  return Rohm;
}

/*** Single digit format ***/
String formNum(uint8_t nmbr){
  // Format to have leading zeros
  if(nmbr<10)
    return "0" + String(nmbr);
  else
    return String(nmbr);
}

bool SysCalib(uint8_t CalM){
  uint8_t i;
  
  switch(CalM){
    case 1 : //No contact & Contact Val - By now with ADC Bits
               DataTask(1);
               
               //0 min, 1 max
               for(i=0;i<nsgnl;i++){
                 if(SDPVals[0][i]>ADCR0[0][i])
                   ADCR0[0][i] = SDPVals[0][i]; //RAWD+
                   
                 if(SDPVals[0][i]<ADCR0[1][i])
                   ADCR0[1][i] = SDPVals[0][i]; //RAWD+
                   
                 if(CLSVals[0][i]>CLSR0[0][i])
                   CLSR0[0][i] = CLSVals[0][i]; //CLSD+
                 
                 if(CLSVals[0][i]<CLSR0[1][i])
                   CLSR0[1][i] = CLSVals[0][i]; //CLSD+
               }
               
               CalIte++;
    break;
  }
}

//----------------------------------------------------------------------------------------------------------------------
// RTC Functions
//----------------------------------------------------------------------------------------------------------------------

/*** Time function ***/
void timeTask(){
  static uint32_t previousMillis = 0;

  uint32_t currentMillis = millis();
  if(currentMillis-previousMillis>=TIME_UPDATE_INTERVAL){
    time_t currentTime = time(NULL);
  
    struct tm * now = localtime(&currentTime);
  
    RTD.dateTime.year = now->tm_year+1900;
    RTD.dateTime.month = now->tm_mon+1;
    RTD.dateTime.day = now->tm_mday;
    RTD.dateTime.hours = now->tm_hour;
    RTD.dateTime.minutes = now->tm_min;
    RTD.dateTime.seconds = now->tm_sec;
    
    //Find a way to summarize this in a notify function
    RTChr.writeValue(RTD.bytes, sizeof RTD.bytes);
    
    previousMillis = currentMillis;
  }
}

/*** Flash Update Time function ***/
void FsTmTask(){
  //+/see if can change the name
  fds_stat_t stats;
  fds_stat(&stats);
  static uint32_t previousTUMlls = 0;

  uint32_t currentTUMlls = millis();
  if(currentTUMlls-previousTUMlls>=FSTM_UPDATE_INTERVAL){

    prefs.fsyear = RTD.dateTime.year;
    prefs.fsmonth = RTD.dateTime.month;
    prefs.fsday = RTD.dateTime.day;
    prefs.fshour = RTD.dateTime.hours;
    prefs.fsmins = RTD.dateTime.minutes;
    prefs.fssecs = RTD.dateTime.seconds;
    
    FSRTC.writePrefs(&prefs, sizeof(prefs));

    if(stats.dirty_records>50)
      FSRTC.garbageCollection();
    
    previousTUMlls = currentTUMlls;
  }
}

/*** RTC SetTime function ***/
void setTime(DTT time){
  struct tm setTime;

  setTime.tm_mon = time.month - 1;      // month are from(0 - 11)
  setTime.tm_year = time.year - 1900;   // years since 1900
  setTime.tm_mday = time.day;           // day of month(0 - 31)
  setTime.tm_hour = time.hours;         // hour(0 - 23)
  setTime.tm_min = time.minutes;        // minutes(0 - 59)
  setTime.tm_sec = time.seconds;        // seconds(0 -   59)

  set_time(mktime(&setTime));
}

//----------------------------------------------------------------------------------------------------------------------
// BLE Handlers
//----------------------------------------------------------------------------------------------------------------------

/*** BLE config when con/disc ***/
void BLECon(BLEDevice central){
  BLE.stopAdvertise();
  BLE.setConnectable(false);  
}

void BLEDisc(BLEDevice central){
  BLE.setConnectable(true);
  BLE.advertise();
}

/*** Config time via BLE ***/
void BLEWrttn(BLEDevice central, BLECharacteristic bleCharacteristic){
  if(bleCharacteristic.uuid()==(const char*)BLE_UUID_DATE_TIME){
    RTChr.readValue(RTD.bytes, sizeof RTD.bytes);
    setTime(RTD.dateTime);
  }
}

void YRWrttn(BLEDevice central, BLECharacteristic characteristic){
  if(RTYr.written()){
    uint16_t RTYear = 0;
    if(RTYr.value()>=2023)
      RTYear = RTYr.value();
    else
      RTYear = 2023;
    DTT dateTime = {RTYear, RTD.dateTime.month, RTD.dateTime.day, RTD.dateTime.hours, RTD.dateTime.minutes, RTD.dateTime.seconds};
    setTime(dateTime);
    
    prefs.fsyear = RTYear;
    FSRTC.writePrefs(&prefs, sizeof(prefs));
  }
}

void MTWrttn(BLEDevice central, BLECharacteristic characteristic){
  if(RTMt.written()){
    uint8_t RTMnt = 0;
    if(RTMt.value()>=1 && RTMt.value()<=12)
      RTMnt = RTMt.value();
    else
      RTMnt = 1;
    
    DTT dateTime = {RTD.dateTime.year, RTMnt, RTD.dateTime.day, RTD.dateTime.hours, RTD.dateTime.minutes, RTD.dateTime.seconds};
    setTime(dateTime);
    
    prefs.fsmonth = RTMnt;
    FSRTC.writePrefs(&prefs, sizeof(prefs));
  }
}

void DYWrttn(BLEDevice central, BLECharacteristic characteristic){
  if(RTDy.written()){
    uint8_t RTDay = 0;
    if(RTDy.value()>=1 && RTDy.value()<=31)
      RTDay = RTDy.value();
    else
      RTDay = 1;
    
    DTT dateTime = {RTD.dateTime.year, RTD.dateTime.month, RTDay, RTD.dateTime.hours, RTD.dateTime.minutes, RTD.dateTime.seconds};
    setTime(dateTime);
    
    prefs.fsday = RTDay;
    FSRTC.writePrefs(&prefs, sizeof(prefs));
  }
}

void HRWrttn(BLEDevice central, BLECharacteristic characteristic){
  if(RTHr.written()){
    DTT dateTime = {RTD.dateTime.year, RTD.dateTime.month, RTD.dateTime.day, RTHr.value(), RTD.dateTime.minutes, RTD.dateTime.seconds};
    setTime(dateTime);
    
    prefs.fshour = RTHr.value();
    FSRTC.writePrefs(&prefs, sizeof(prefs));
  }
}

void MNWrttn(BLEDevice central, BLECharacteristic characteristic){
  if(RTMn.written()){
    DTT dateTime = {RTD.dateTime.year, RTD.dateTime.month, RTD.dateTime.day, RTD.dateTime.hours, RTMn.value(), RTD.dateTime.seconds};
    setTime(dateTime);

    prefs.fsmins = RTMn.value();
    FSRTC.writePrefs(&prefs, sizeof(prefs));
  }
}

void SCWrttn(BLEDevice central, BLECharacteristic characteristic){
  if(RTSc.written()){
    DTT dateTime = {RTD.dateTime.year, RTD.dateTime.month, RTD.dateTime.day, RTD.dateTime.hours, RTD.dateTime.minutes, RTSc.value()};
    setTime(dateTime);
    
    prefs.fssecs = RTSc.value();
    FSRTC.writePrefs(&prefs, sizeof(prefs));
  }
}

/*** BLE handlers fun ***/
void readPot(BLEDevice central, BLECharacteristic characteristic){
  PSet.writeValue(DPRVal);
}

void setPot(BLEDevice central, BLECharacteristic characteristic){
  if(PSet.written())
    if(PSet.value()>=500 && PSet.value()<=100000)
      DPRVal = PSet.value();
    else
      DPRVal = 50000;
}

void readFor(BLEDevice central, BLECharacteristic characteristic){
  FSet.writeValue(TForce);
}

void setFor(BLEDevice central, BLECharacteristic characteristic){
  if(FSet.written())
    if(FSet.value()>0 && FSet.value()<1000)
      TForce = FSet.value();
    else
      TForce = 244;
}

void readRep(BLEDevice central, BLECharacteristic characteristic){
  CSet.writeValue(TReps);
}

void setRep(BLEDevice central, BLECharacteristic characteristic){
  if(CSet.written())
    if(CSet.value()>0 && CSet.value()<10000)
      TReps = CSet.value();
    else
      TReps = 100;
}

void readCyc(BLEDevice central, BLECharacteristic characteristic){
  TCyc.writeValue(TCycle);
}

void readFid(BLEDevice central, BLECharacteristic characteristic){
  SDFId.writeValue(fid);
}

void readSam(BLEDevice central, BLECharacteristic characteristic){
  SAMSt.writeValue(isSamp);
}

void setSam(BLEDevice central, BLECharacteristic characteristic){
  if(SAMSt.written()){
    if(SAMSt.value()==1 && !isSamp){
      isSamp = true, is1stIt = true;
    }else if(SAMSt.value()==0 && isSamp){
      isSamp = false, isLstIt = true;
    }
  }
}

void readDsp(BLEDevice central, BLECharacteristic characteristic){
  StDp.writeValue(DispM);
}

void setDsp(BLEDevice central, BLECharacteristic characteristic){
  if(StDp.written()){
    if(StDp.value()>0){
      DispM = StDp.value();
    }else
      DispM = 0;
  }
}

void readFsm(BLEDevice central, BLECharacteristic characteristic){
  SAMFs.writeValue(sys_fs_ms);
}

void setFsm(BLEDevice central, BLECharacteristic characteristic){
  if(SAMFs.written())
    if(SAMFs.value()>=100 && SAMFs.value()<=10000)
      sys_fs_ms = SAMFs.value();
    else
      sys_fs_ms = 500;
}

void readLed(BLEDevice central, BLECharacteristic characteristic){
  SyL1.writeValue(isLEDH);
}

void setLed(BLEDevice central, BLECharacteristic characteristic){
  if(SyL1.written()){
    if(SyL1.value()==1)
      isLEDH = true;
    else
      isLEDH = false;
  }
}

void readCal(BLEDevice central, BLECharacteristic characteristic){
  SCal.writeValue(CalSt);
}

void setCal(BLEDevice central, BLECharacteristic characteristic){
  if(SCal.written()){
    if(SCal.value()>0)
      CalSt = SCal.value();
    else
      CalSt = 0;
  }
}
  
void setKll(BLEDevice central, BLECharacteristic characteristic){
  if(KllChar.written() && KllChar.value()==1){
    MUXDis(0);
    BLE.stopAdvertise();
    BLE.setConnectable(false);
    
    BLE.end();
    SPI.end();
    SD.end();
    
    NRF_UARTE0->ENABLE = UARTE_ENABLE_ENABLE_Disabled;                //disable UART
    NRF_UARTE1->ENABLE = UARTE_ENABLE_ENABLE_Disabled;                //disable UART
    NRF_SAADC ->ENABLE = (SAADC_ENABLE_ENABLE_Disabled << SAADC_ENABLE_ENABLE_Pos); //disable ADC
    NRF_PWM0  ->ENABLE = (PWM_ENABLE_ENABLE_Disabled << PWM_ENABLE_ENABLE_Pos);   //disable all pwm instance
    NRF_PWM1  ->ENABLE = (PWM_ENABLE_ENABLE_Disabled << PWM_ENABLE_ENABLE_Pos);
    NRF_PWM2  ->ENABLE = (PWM_ENABLE_ENABLE_Disabled << PWM_ENABLE_ENABLE_Pos);
    NRF_TWIM1 ->ENABLE = (TWIM_ENABLE_ENABLE_Disabled << TWIM_ENABLE_ENABLE_Pos); //disable TWI Master
    NRF_TWIS1 ->ENABLE = (TWIS_ENABLE_ENABLE_Disabled << TWIS_ENABLE_ENABLE_Pos); //disable TWI Slave

//nrf_uarte_task_trigger(NRF_UARTE0, NRF_UARTE_TASK_STOPRX);
//while(!nrf_uarte_event_check(NRF_UARTE0, NRF_UARTE_EVENT_RXTO));
//NRF_UARTE0->ENABLE = 0;
//NRF_UART0->ENABLE = 0;

//Disable DC/DC converter pin (doesn't lower current)
////NRF_POWER->DCDCEN = 0x0000001; //POWER_DCDCEN_DCDCEN_Enabled; //1;
//nrf_power_dcdcen_set(true);
    
    digitalWrite(SYSLED, HIGH); //TURN ON LED
    digitalWrite(DPCS, LOW); // Deselect the MCP41100T
    digitalWrite(SDCS, LOW); // Deselect the SDCard
    delay(50);
    digitalWrite(32u, HIGH); //PIN_ENABLE_I2C_PULLUP
    digitalWrite(34u, LOW);  //HIGH TO USE 3V3_2 SUPPLY
    digitalWrite(SYSLED, LOW); //TURN OFF LED
    
    NRF_POWER->SYSTEMOFF = 1; //Shutdown MCU
  }
}
