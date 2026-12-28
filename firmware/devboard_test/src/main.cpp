// Totem bulky prototype: hardware test and a small demo.
// Type a letter in the serial monitor (115200 baud):
//   c  camera: take one picture and report its size
//   m  microphone: listen for 3 seconds and report the sound level
//   s  speaker: play a quiet tone for 1 second
//   a  all three in turn
//   r  demo: take a picture, record 4 seconds, play the recording back
// Pressing the BOOT button does the same as "r".
// With Wi-Fi set up (src/secrets.h), the last picture and recording are at the address the board prints.
#include <Arduino.h>
#include <WiFi.h>
#include <WebServer.h>
#include "esp_camera.h"
#include "ESP_I2S.h"
#include "pins.h"
#if __has_include("secrets.h")
#include "secrets.h"
#define HAVE_WIFI 1
#else
#define HAVE_WIFI 0
#endif

static const int SAMPLE_RATE = 16000;
// PROPOSED values, to be tuned by ear on the real parts.
static const float SPEAKER_LEVEL = 0.05f;   // test tone, fraction of full scale (speaker is rated 0.25 W)
static const float SPEAKER_LIMIT = 0.10f;   // nothing louder than this fraction of full scale reaches the amplifier
static const float PLAY_SCALE    = 0.25f;   // recording is multiplied by this for playback, then limited
static const int   MIC_GAIN      = 16;      // recording gain; the microphone's raw level for speech is low
static const int   RECORD_SECONDS = 4;

static bool cam_ok = false, mic_ok = false, amp_ok = false, wifi_ok = false;
static WebServer server(80);
static uint8_t *photo = NULL; static size_t photo_len = 0;
static int16_t *rec = NULL;   static size_t rec_samples = 0;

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

static I2SClass mic, amp;

static bool mic_begin() {
  mic.setPins(MIC_PIN_SCK, MIC_PIN_WS, -1, MIC_PIN_SD);
  // INMP441 sends 24 bits in a 32-bit slot, on the left slot when its L/R pin is at GND
  if (!mic.begin(I2S_MODE_STD, SAMPLE_RATE, I2S_DATA_BIT_WIDTH_32BIT, I2S_SLOT_MODE_MONO, I2S_STD_SLOT_LEFT)) {
    Serial.println("MIC     FAIL  could not start"); return false; }
  return true;
}

static void mic_test() {
  if (!mic_ok) { Serial.println("MIC     FAIL  not started"); return; }
  Serial.println("MIC     listening for 3 seconds: talk or clap near the microphone");
  static int32_t buf[256];
  int32_t peak = 0; double sum = 0, total = 0; uint32_t n = 0; bool all_same = true; int32_t first = 0;
  mic.readBytes((char *)buf, sizeof buf);                             // drop the start-up samples
  uint32_t t0 = millis();
  while (millis() - t0 < 3000) {
    size_t got = mic.readBytes((char *)buf, sizeof buf);
    for (size_t i = 0; i < got / 4; i++) {
      int32_t v = buf[i] >> 8;                                        // 24-bit sample
      if (n == 0) first = v; else if (v != first) all_same = false;
      if (abs(v) > peak) peak = abs(v);
      sum += (double)v * v; total += v; n++;
    }
  }
  double mean = n ? total / n : 0;
  double rms = n ? sqrt(fabs(sum / n - mean * mean)) : 0;             // level with the fixed offset removed
  if (n == 0) { Serial.println("MIC     FAIL  no samples arrived"); return; }
  if (all_same) { Serial.printf("MIC     FAIL  every sample is %d: check the SD, SCK and WS wires and power\n", (int)first); return; }
  Serial.printf("MIC     PASS  level %.0f (offset %.0f removed), loudest %d of 8388607\n", rms, mean, (int)peak);
}

static bool amp_begin() {
  amp.setPins(AMP_PIN_BCLK, AMP_PIN_LRC, AMP_PIN_DIN);
  if (!amp.begin(I2S_MODE_STD, SAMPLE_RATE, I2S_DATA_BIT_WIDTH_16BIT, I2S_SLOT_MODE_STEREO)) {
    Serial.println("SPEAKER FAIL  could not start"); return false; }
  return true;
}

static void speaker_test() {
  if (!amp_ok) { Serial.println("SPEAKER FAIL  not started"); return; }
  static int16_t buf[512];                                            // 256 stereo frames
  float phase = 0; const float step = 2 * PI * 440.0f / SAMPLE_RATE;
  for (int block = 0; block < SAMPLE_RATE / 256; block++) {           // about 1 second
    for (int i = 0; i < 256; i++) {
      int16_t v = (int16_t)(sinf(phase) * 32767 * SPEAKER_LEVEL);
      phase += step; if (phase > 2 * PI) phase -= 2 * PI;
      buf[2 * i] = v; buf[2 * i + 1] = v;
    }
    amp.write((const uint8_t *)buf, sizeof buf);
  }
  memset(buf, 0, sizeof buf);
  for (int i = 0; i < 8; i++) amp.write((const uint8_t *)buf, sizeof buf);   // silence, so the tone does not repeat
  Serial.println("SPEAKER played a quiet tone for 1 second. Did you hear it? (The board cannot tell.)");
}

static void run_all() { camera_test(); mic_test(); speaker_test(); Serial.println("---"); }

static void play(const int16_t *mono, size_t count) {
  static int16_t buf[512];
  const int limit = (int)(32767 * SPEAKER_LIMIT);
  for (size_t pos = 0; pos < count; pos += 256) {
    size_t n = min((size_t)256, count - pos);
    for (size_t i = 0; i < n; i++) {
      int v = (int)(mono[pos + i] * PLAY_SCALE);
      if (v > limit) v = limit; if (v < -limit) v = -limit;
      buf[2 * i] = (int16_t)v; buf[2 * i + 1] = (int16_t)v;
    }
    amp.write((const uint8_t *)buf, n * 4);
  }
  memset(buf, 0, sizeof buf);
  for (int i = 0; i < 8; i++) amp.write((const uint8_t *)buf, sizeof buf);
}

static void demo() {
  Serial.println("DEMO    start");
  if (cam_ok) {
    camera_fb_t *fb = esp_camera_fb_get();
    if (fb) { esp_camera_fb_return(fb); fb = esp_camera_fb_get(); }
    if (fb) {
      if (photo) free(photo);
      photo = (uint8_t *)ps_malloc(fb->len);
      if (photo) { memcpy(photo, fb->buf, fb->len); photo_len = fb->len; } else photo_len = 0;
      Serial.printf("DEMO    picture taken, %u bytes\n", (unsigned)fb->len);
      esp_camera_fb_return(fb);
    } else Serial.println("DEMO    FAIL  no picture");
  }
  if (mic_ok && rec) {
    Serial.printf("DEMO    recording %d seconds: speak now\n", RECORD_SECONDS);
    static int32_t buf[256];
    size_t got = mic.readBytes((char *)buf, sizeof buf);              // first block: sets the starting offset
    double dc = 0; size_t n0 = got / 4;
    for (size_t i = 0; i < n0; i++) dc += buf[i] >> 8;
    if (n0) dc /= n0;
    const size_t want = (size_t)SAMPLE_RATE * RECORD_SECONDS;
    rec_samples = 0; uint32_t t0 = millis();
    while (rec_samples < want && millis() - t0 < (uint32_t)(RECORD_SECONDS + 3) * 1000) {
      got = mic.readBytes((char *)buf, sizeof buf);
      for (size_t i = 0; i < got / 4 && rec_samples < want; i++) {
        double x = buf[i] >> 8;
        dc += (x - dc) / 1024.0;                                      // follows the microphone's slow offset
        long v = (long)((x - dc) * MIC_GAIN / 256.0);
        if (v > 32767) v = 32767; if (v < -32768) v = -32768;
        rec[rec_samples++] = (int16_t)v;
      }
    }
    Serial.printf("DEMO    recorded %u samples\n", (unsigned)rec_samples);
    if (amp_ok && rec_samples) { Serial.println("DEMO    playing it back"); play(rec, rec_samples); }
  }
  if (wifi_ok) Serial.printf("DEMO    done. See it at http://%s/\n", WiFi.localIP().toString().c_str());
  else Serial.println("DEMO    done (no Wi-Fi, so nothing to view on the computer)");
}

static void page_root() {
  server.send(200, "text/html",
    "<html><body style='font-family:sans-serif'><h3>Totem bulky prototype</h3>"
    "<p><a href='/capture'>Take a new picture and recording</a> (takes about 10 seconds)</p>"
    "<p><img src='/photo.jpg' style='max-width:100%'></p>"
    "<p><audio controls src='/audio.wav'></audio></p></body></html>");
}

static void page_photo() {
  if (!photo_len) { server.send(404, "text/plain", "no picture yet"); return; }
  server.send_P(200, "image/jpeg", (const char *)photo, photo_len);
}

static void page_audio() {
  if (!rec_samples) { server.send(404, "text/plain", "no recording yet"); return; }
  uint32_t bytes = rec_samples * 2, rate = SAMPLE_RATE, u32; uint16_t u16;
  uint8_t h[44];
  memcpy(h, "RIFF", 4); u32 = 36 + bytes; memcpy(h + 4, &u32, 4); memcpy(h + 8, "WAVEfmt ", 8);
  u32 = 16; memcpy(h + 16, &u32, 4); u16 = 1; memcpy(h + 20, &u16, 2); memcpy(h + 22, &u16, 2);
  memcpy(h + 24, &rate, 4); u32 = rate * 2; memcpy(h + 28, &u32, 4);
  u16 = 2; memcpy(h + 32, &u16, 2); u16 = 16; memcpy(h + 34, &u16, 2);
  memcpy(h + 36, "data", 4); memcpy(h + 40, &bytes, 4);
  server.setContentLength(44 + bytes);
  server.send(200, "audio/wav", "");
  server.sendContent((const char *)h, 44);
  server.sendContent((const char *)rec, bytes);
}

static void page_capture() {
  demo();
  server.sendHeader("Location", "/");
  server.send(303, "text/plain", "");
}

static void wifi_begin() {
#if HAVE_WIFI
  Serial.printf("WIFI    joining \"%s\"", WIFI_NAME);
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_NAME, WIFI_PASSWORD);
  for (int i = 0; i < 40 && WiFi.status() != WL_CONNECTED; i++) { delay(500); Serial.print("."); }
  Serial.println();
  if (WiFi.status() != WL_CONNECTED) { Serial.println("WIFI    FAIL  could not join (check the name, password, and that it is a 2.4 GHz network)"); return; }
  wifi_ok = true;
  server.on("/", page_root); server.on("/photo.jpg", page_photo);
  server.on("/audio.wav", page_audio); server.on("/capture", page_capture);
  server.begin();
  Serial.printf("WIFI    joined. Open http://%s/ on a computer on the same Wi-Fi\n", WiFi.localIP().toString().c_str());
#else
  Serial.println("WIFI    not set up (no src/secrets.h); everything else still works");
#endif
}

void setup() {
  Serial.begin(115200);
  delay(1500);
  pinMode(BUTTON_PIN, INPUT_PULLUP);
  pinMode(MIC_PIN_GND, OUTPUT); digitalWrite(MIC_PIN_GND, LOW);     // stand-in ground for the microphone
  pinMode(MIC_PIN_LR, OUTPUT); digitalWrite(MIC_PIN_LR, LOW);       // L/R low: the microphone uses the left slot
  Serial.println("\nTotem bulky prototype: hardware test and demo");
  Serial.printf("Extra RAM (PSRAM): %s\n", psramFound() ? "found" : "NOT found");
  cam_ok = camera_begin(); mic_ok = mic_begin(); amp_ok = amp_begin();
  rec = (int16_t *)ps_malloc((size_t)SAMPLE_RATE * RECORD_SECONDS * 2);
  if (!rec) Serial.println("DEMO    no memory for the recording");
  wifi_begin();
  Serial.println("Type c, m, s, a (tests) or r (demo), or press the BOOT button for the demo.");
}

void loop() {
  if (wifi_ok) server.handleClient();
  if (Serial.available()) {
    switch (Serial.read()) {
      case 'c': camera_test(); break;
      case 'm': mic_test(); break;
      case 's': speaker_test(); break;
      case 'a': run_all(); break;
      case 'r': demo(); break;
    }
  }
  if (digitalRead(BUTTON_PIN) == LOW) {
    delay(30);
    if (digitalRead(BUTTON_PIN) == LOW) { demo(); while (digitalRead(BUTTON_PIN) == LOW) delay(10); }
  }
  delay(2);
}
