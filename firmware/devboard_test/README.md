# Hardware test for the bulky prototype

For the bought ESP32-S3-WROOM N16R8 camera board (OV3660), an INMP441 microphone and a MAX98357A
amplifier. This is not the Totem board's firmware.

**State: written, not compiled in the session that wrote it (the build tool's package site is blocked there).**
It uses the ESP_I2S library of Arduino core 3.x; the first build on the owner's Mac failed on the older `driver/i2s.h`. The camera pin map in `src/pins.h` is the one commonly published for this board type and is
PROPOSED until the camera test passes on the real board.

## Wiring (all with female-to-female jumper wires)

| Module pin | Board pin |
|---|---|
| Microphone VDD | 3V3 |
| Microphone GND | 21 (driven low by the firmware; the board has one GND pin) |
| Microphone L/R | 47 (driven low by the firmware) |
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
computer, Upload, then open the serial monitor at 115200. Type `c`, `m`, `s` or `a` for the tests.

Demo: type `r` or press BOOT. It takes a picture, records 4 seconds and plays the recording back. For
Wi-Fi, copy `src/secrets.example.h` to `src/secrets.h` and fill it in; the board then prints an address
where the last picture and recording can be seen.

Results on the owner's board, 2026-12-28: camera PASS (OV3660, 640x480), microphone responds to sound,
speaker tone heard. The demo and Wi-Fi code that followed has not been compiled or run by its author.
