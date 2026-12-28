# Hardware test for the bulky prototype

For the bought ESP32-S3-WROOM N16R8 camera board (OV3660), an INMP441 microphone and a MAX98357A
amplifier. This is not the Totem board's firmware.

**State: written, not compiled and not run.** The build tool's package site is blocked in the session that
wrote it. The camera pin map in `src/pins.h` is the one commonly published for this board type and is
PROPOSED until the camera test passes on the real board.

## Wiring (all with female-to-female jumper wires)

| Module pin | Board pin |
|---|---|
| Microphone VDD | 3V3 |
| Microphone GND | GND |
| Microphone L/R | GND |
| Microphone SCK | 1 |
| Microphone WS | 2 |
| Microphone SD | 42 |
| Amplifier VIN | 5V |
| Amplifier GND | GND |
| Amplifier BCLK | 41 |
| Amplifier LRC | 40 |
| Amplifier DIN | 39 |
| Amplifier GAIN, SD | leave unconnected |
| Speaker | the amplifier's green terminal, either way round |

Do not connect anything to pins 35, 36, 37.

## Use

Open this folder in Visual Studio Code with PlatformIO, plug the board's serial USB-C port into the
computer, Upload, then open the serial monitor at 115200. Type `c`, `m`, `s` or `a`, or press BOOT.
