// Totem bulky prototype: hardware test.
// Type a letter in the serial monitor (115200 baud):
//   c  camera: take one picture and report its size
//   m  microphone: listen for 3 seconds and report the sound level
//   s  speaker: play a quiet tone for 1 second
//   a  all three in turn
// Pressing the BOOT button does the same as "a".
#include <Arduino.h>
#include "esp_camera.h"
#include "driver/i2s.h"
#include "pins.h"

static const int SAMPLE_RATE = 16000;
// Speaker volume cap: the test speaker is rated 0.25 W. 0.05 of full scale is a whisper-level tone.
static const float SPEAKER_LEVEL = 0.05f;

static bool cam_ok = false, mic_ok = false, amp_ok = false;

static bool camera_begin() {
  camera_config_t c = {};
  c.ledc_channel = LEDC_CHANNEL_0; c.ledc_timer = LEDC_TIMER_0;
  c.pin_d0 = CAM_PIN_D0; c.pin_d1 = CAM_PIN_D1; c.pin_d2 = CAM_PIN_D2; c.pin_d3 = CAM_PIN_D3;
  c.pin_d4 = CAM_PIN_D4; c.pin_d5 = CAM_PIN_D5; c.pin_d6 = CAM_PIN_D6; c.pin_d7 = CAM_PIN_D7;
  c.pin_xclk = CAM_PIN_XCLK; c.pin_pclk = CAM_PIN_PCLK; c.pin_vsync = CAM_PIN_VSYNC; c.pin_href = CAM_PIN_HREF;
  c.pin_sccb_sda = CAM_PIN_SIOD; c.pin_sccb_scl = CAM_PIN_SIOC;
  c.pin_pwdn = CAM_PIN_PWDN; c.pin_reset = CAM_PIN_RESET;
  c.xclk_freq_hz = 20000000;
  c.pixel_format = PIXFORMAT_JPEG;
  c.frame_size = FRAMESIZE_VGA;
  c.jpeg_quality = 12;
  c.fb_count = 1;
  c.fb_location = psramFound() ? CAMERA_FB_IN_PSRAM : CAMERA_FB_IN_DRAM;
  c.grab_mode = CAMERA_GRAB_LATEST;
  esp_err_t e = esp_camera_init(&c);
  if (e != ESP_OK) { Serial.printf("CAMERA  FAIL  could not start (error 0x%x)\n", e); return false; }
  sensor_t *s = esp_camera_sensor_get();
  Serial.printf("CAMERA  started, sensor id 0x%04x%s\n", s->id.PID, s->id.PID == OV3660_PID ? " (OV3660)" : "");
  return true;
}

static void camera_test() {
  if (!cam_ok) { Serial.println("CAMERA  FAIL  not started"); return; }
  camera_fb_t *fb = esp_camera_fb_get();
  if (fb) { esp_camera_fb_return(fb); fb = esp_camera_fb_get(); }   // the first frame after start is often dark
  if (!fb) { Serial.println("CAMERA  FAIL  no picture came back"); return; }
  bool jpeg = fb->len > 3 && fb->buf[0] == 0xFF && fb->buf[1] == 0xD8;
  Serial.printf("CAMERA  %s  %ux%u, %u bytes%s\n", jpeg ? "PASS" : "FAIL", fb->width, fb->height, (unsigned)fb->len,
                jpeg ? "" : " (not a JPEG)");
  esp_camera_fb_return(fb);
}

static bool mic_begin() {
  i2s_config_t cfg = {};
  cfg.mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_RX);
  cfg.sample_rate = SAMPLE_RATE;
  cfg.bits_per_sample = I2S_BITS_PER_SAMPLE_32BIT;      // INMP441 sends 24 bits in a 32-bit slot
  cfg.channel_format = I2S_CHANNEL_FMT_ONLY_LEFT;       // L/R pin of the microphone to GND
  cfg.communication_format = I2S_COMM_FORMAT_STAND_I2S;
  cfg.dma_buf_count = 4; cfg.dma_buf_len = 256;
  i2s_pin_config_t pins = {};
  pins.mck_io_num = I2S_PIN_NO_CHANGE; pins.bck_io_num = MIC_PIN_SCK; pins.ws_io_num = MIC_PIN_WS;
  pins.data_out_num = I2S_PIN_NO_CHANGE; pins.data_in_num = MIC_PIN_SD;
  if (i2s_driver_install(I2S_NUM_0, &cfg, 0, NULL) != ESP_OK || i2s_set_pin(I2S_NUM_0, &pins) != ESP_OK) {
    Serial.println("MIC     FAIL  could not start"); return false; }
  return true;
}

static void mic_test() {
  if (!mic_ok) { Serial.println("MIC     FAIL  not started"); return; }
  Serial.println("MIC     listening for 3 seconds: talk or clap near the microphone");
  static int32_t buf[256];
  size_t got; int32_t peak = 0; double sum = 0; uint32_t n = 0; bool all_same = true; int32_t first = 0;
  i2s_read(I2S_NUM_0, buf, sizeof buf, &got, portMAX_DELAY);          // drop the start-up samples
  uint32_t t0 = millis();
  while (millis() - t0 < 3000) {
    i2s_read(I2S_NUM_0, buf, sizeof buf, &got, portMAX_DELAY);
    for (size_t i = 0; i < got / 4; i++) {
      int32_t v = buf[i] >> 8;                                        // 24-bit sample
      if (n == 0) first = v; else if (v != first) all_same = false;
      if (abs(v) > peak) peak = abs(v);
      sum += (double)v * v; n++;
    }
  }
  double rms = n ? sqrt(sum / n) : 0;
  if (all_same) { Serial.printf("MIC     FAIL  every sample is %d: check the SD, SCK and WS wires and power\n", (int)first); return; }
  Serial.printf("MIC     PASS  level %.0f, loudest %d (of 8388607). Quiet room: a few hundred; speech nearby: thousands\n", rms, (int)peak);
}

static bool amp_begin() {
  i2s_config_t cfg = {};
  cfg.mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_TX);
  cfg.sample_rate = SAMPLE_RATE;
  cfg.bits_per_sample = I2S_BITS_PER_SAMPLE_16BIT;
  cfg.channel_format = I2S_CHANNEL_FMT_RIGHT_LEFT;
  cfg.communication_format = I2S_COMM_FORMAT_STAND_I2S;
  cfg.dma_buf_count = 4; cfg.dma_buf_len = 256;
  cfg.tx_desc_auto_clear = true;
  i2s_pin_config_t pins = {};
  pins.mck_io_num = I2S_PIN_NO_CHANGE; pins.bck_io_num = AMP_PIN_BCLK; pins.ws_io_num = AMP_PIN_LRC;
  pins.data_out_num = AMP_PIN_DIN; pins.data_in_num = I2S_PIN_NO_CHANGE;
  if (i2s_driver_install(I2S_NUM_1, &cfg, 0, NULL) != ESP_OK || i2s_set_pin(I2S_NUM_1, &pins) != ESP_OK) {
    Serial.println("SPEAKER FAIL  could not start"); return false; }
  return true;
}

static void speaker_test() {
  if (!amp_ok) { Serial.println("SPEAKER FAIL  not started"); return; }
  static int16_t buf[512];                                            // 256 stereo frames
  size_t wrote; float phase = 0; const float step = 2 * PI * 440.0f / SAMPLE_RATE;
  for (int block = 0; block < SAMPLE_RATE / 256; block++) {           // about 1 second
    for (int i = 0; i < 256; i++) {
      int16_t v = (int16_t)(sinf(phase) * 32767 * SPEAKER_LEVEL);
      phase += step; if (phase > 2 * PI) phase -= 2 * PI;
      buf[2 * i] = v; buf[2 * i + 1] = v;
    }
    i2s_write(I2S_NUM_1, buf, sizeof buf, &wrote, portMAX_DELAY);
  }
  i2s_zero_dma_buffer(I2S_NUM_1);
  Serial.println("SPEAKER played a quiet tone for 1 second. Did you hear it? (The board cannot tell.)");
}

static void run_all() { camera_test(); mic_test(); speaker_test(); Serial.println("---"); }

void setup() {
  Serial.begin(115200);
  delay(1500);
  pinMode(BUTTON_PIN, INPUT_PULLUP);
  Serial.println("\nTotem bulky prototype: hardware test");
  Serial.printf("Extra RAM (PSRAM): %s\n", psramFound() ? "found" : "NOT found");
  cam_ok = camera_begin(); mic_ok = mic_begin(); amp_ok = amp_begin();
  Serial.println("Type c (camera), m (microphone), s (speaker) or a (all), or press the BOOT button.");
}

void loop() {
  if (Serial.available()) {
    switch (Serial.read()) {
      case 'c': camera_test(); break;
      case 'm': mic_test(); break;
      case 's': speaker_test(); break;
      case 'a': run_all(); break;
    }
  }
  if (digitalRead(BUTTON_PIN) == LOW) {
    delay(30);
    if (digitalRead(BUTTON_PIN) == LOW) { run_all(); while (digitalRead(BUTTON_PIN) == LOW) delay(10); }
  }
  delay(10);
}
