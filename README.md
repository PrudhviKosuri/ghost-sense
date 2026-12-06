# Ghost Sense

Camera-free motion detection with a single ESP32 and Wi-Fi signal strength, measured against webcam-labelled recordings. Built toward a room sensor that checks in with the person before alerting anyone, and that an LLM agent can query.

**Status:** working, validated prototype of the sensing layer. Check-in tier, LLM layer and last-resort photo are in progress.

> Not a medical or safety device. Research/learning project.

## How it works

1. The ESP32 sends 20 DNS queries per second to the router. Each reply is a Wi-Fi frame it can measure, so no laptop or second device is needed.
2. A Wi-Fi callback keeps only HT frames from the router and records their RSSI (signal strength).
3. Every second it computes the standard deviation of RSSI. If it exceeds 1.8 dB, that second is flagged.
4. MOTION is declared when at least 2 of the last 5 seconds are flagged. The OLED shows MOTION or CLEAR.

## Hardware

- OceanLabz ESP32 AI starter kit (classic ESP32-D0WD-V3, no PSRAM)
- 0.96" SSD1306 OLED (I2C: SDA = GPIO 21, SCL = GPIO 22)
- 2.4 GHz Wi-Fi router
- For evaluation only: a laptop with a webcam

## Repo layout

```
firmware/ghost_sense/   Arduino sketch (copy secrets.example.h to secrets.h)
tools/record.py         records ESP32 output + webcam video + keypress labels
tools/analyze.py        scores the detector against the labels, replays thresholds offline
tools/sender.py         legacy laptop traffic generator (no longer needed)
```

## Setup

1. Install Arduino IDE 2.x, the "esp32 by Espressif Systems" board package, and the Adafruit SSD1306 and Adafruit GFX libraries.
2. Copy `firmware/ghost_sense/secrets.example.h` to `secrets.h` and enter your 2.4 GHz Wi-Fi details.
3. Select board "ESP32 Dev Module" and upload (use upload speed 115200 if uploads fail).
4. Open the Serial Monitor at 115200. You should see lines like `rssi=-55.0 base=-55.0 dev=0.00 sd=0.74 motion=0`.

## Evaluating it

```
pip install opencv-python pyserial pandas numpy
cd tools
python3 record.py /dev/cu.usbserial-XXXX
python3 analyze.py sessions/<file>.csv
```

Quit Arduino IDE first (it holds the serial port). In the video window press `s` still, `w` walk, `v` wave, `e` empty room, `o` other people moving, `q` quit. Rows labelled `other` are not scored, and the first 6 s after each label change are ignored. Recordings are saved to `tools/sessions/` (git-ignored; they contain video of the tester).

## Results

Setup: board about 12-14 ft from the router, wall in between, one person, one room. Ground truth is keypress labels, cross-checked with webcam frame differencing (about 0.09-0.13 changed pixels while walking vs about 0.0002 when still).

| | Session 1 (rule chosen on this) | Session 2 (held out) |
|---|---|---|
| Seconds scored | 326 (98 motion) | 399 (112 motion) |
| Detection (motion seconds flagged) | 96.9% | 96.4% |
| False alarms (still/empty seconds flagged) | 1.3% | 0.3% |
| Earlier rule (baseline deviation + sd): false alarms | 27.6% | 84.7% |

- Seconds are not independent: each session contains only a few separate walking bouts. Read this as "held up across two sessions", not as a benchmark accuracy.
- Both sessions were recorded the same evening with the same placement.
- About 9% of 23 seconds labelled "other people moving nearby" exceeded the threshold (small sample).

## Engineering log

- **ESP32 pings the router for traffic:** packet rate collapsed after about 20 s with `ping_sock: send error`. Replaced by a laptop UDP stream, then by on-device DNS queries (20/s), which stayed steady at 20 usable frames/s.
- **CSI amplitude-change score:** did not separate still from moving, including in an empty room. Abandoned.
- **Wi-Fi mode switching hypothesis:** logged sig_mode, MCS, bandwidth and noise floor. Nearly constant, so not the cause.
- **Mixed frame types:** averaging legacy and HT frames inflated RSSI noise. Fixed by using HT frames only.
- **Baseline-deviation rule latched on MOTION:** after a lasting RSSI level shift the baseline could not recover, giving 85% false alarms on a held-out session. Camera-labelled recordings exposed it. Removing the rule (sd only) cut false alarms to 0.3% with detection unchanged.

## Limitations

- Detects movement crossing the link. It cannot detect a person sitting or lying still.
- RSSI based (coarse), not full CSI features.
- Anyone moving near the link can mask or trigger it.
- Tuned and tested in one home with one tester.
- Classic ESP32 only: no on-device LLM or vision.

## Privacy and ethics

No camera or microphone audio is used at run time. The webcam is only used during evaluation, on the tester. Any real deployment needs the monitored person's informed consent. A future photo step would only run after the person fails to answer a check-in, and would be described plainly to them.

## Roadmap

- [x] Standalone traffic generation on the ESP32
- [x] Webcam-labelled evaluation tooling
- [x] Held-out validation of the sd rule
- [ ] Sessions on other days and other placements
- [ ] Check-in tier (button first, then clap) and inactivity timer
- [ ] `/status` endpoint and MCP server so an LLM can answer "was anyone in the room?"
- [ ] Last-resort photo to a vision model, with uncertainty reported
- [ ] Demo video and architecture diagram
