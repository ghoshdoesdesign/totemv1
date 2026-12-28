// Pin map for the bulky prototype. PROPOSED: not yet confirmed on the real board.
//
// Camera pins: the map commonly published for this board type (ESP32-S3-WROOM camera board with
// two USB-C ports). The seller's own pin table has not been read. The camera test confirms it:
// if these are wrong, the camera fails to start and the test says so.
#pragma once

#define CAM_PIN_PWDN  -1
#define CAM_PIN_RESET -1
#define CAM_PIN_XCLK  15
#define CAM_PIN_SIOD  4
#define CAM_PIN_SIOC  5
#define CAM_PIN_D7    16
#define CAM_PIN_D6    17
#define CAM_PIN_D5    18
#define CAM_PIN_D4    12
#define CAM_PIN_D3    10
#define CAM_PIN_D2    8
#define CAM_PIN_D1    9
#define CAM_PIN_D0    11
#define CAM_PIN_VSYNC 6
#define CAM_PIN_HREF  7
#define CAM_PIN_PCLK  13

// Microphone (INMP441) and amplifier (MAX98357A): six neighbouring pins on the board's edge
// that the camera map above leaves free. Pins 35, 36, 37 are used inside the module (8 MB RAM)
// and must stay unconnected.
#define MIC_PIN_SCK   1
#define MIC_PIN_WS    2
#define MIC_PIN_SD    42
#define AMP_PIN_BCLK  41
#define AMP_PIN_LRC   40
#define AMP_PIN_DIN   39

// The board has only one GND pin, and it goes to the amplifier. These two pins are driven low by the
// firmware and stand in for ground on the microphone, which draws about 1.4 mA (INMP441).
#define MIC_PIN_GND   21
#define MIC_PIN_LR    47

#define BUTTON_PIN    0     // the board's BOOT button
