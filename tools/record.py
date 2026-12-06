"""
Ghost Sense recorder: logs the ESP32 detector output and a webcam together.

Usage:  python3 record.py [serial_port] [camera_index]
Keys (click the preview window first):
    s = still (person present, not moving)
    w = walking across the link
    v = waving near the board
    e = empty room (nobody in the house area covered)
    o = other people moving nearby (ignored when scoring)
    n = no label (ignored when scoring)
    q = quit and save

Output (in ./sessions/):  <timestamp>.csv  (one row per second)
                          <timestamp>.mp4  (video with sensor overlay)
Videos contain you. Keep them private (never commit them to GitHub).
"""
import csv
import os
import re
import sys
import threading
import time
from datetime import datetime

import cv2
import serial

PORT = sys.argv[1] if len(sys.argv) > 1 else "/dev/cu.usbserial-110"
CAM = int(sys.argv[2]) if len(sys.argv) > 2 else 0
FPS = 15

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
os.makedirs("sessions", exist_ok=True)
base = f"sessions/{stamp}"

# Matches the line printed by the standalone detector sketch:
# rssi=-55.0 base=-55.0 dev=0.00 sd=0.74 motion=0
LINE = re.compile(r"rssi=(-?[\d.]+) base=(-?[\d.]+) dev=([\d.]+) sd=([\d.]+) motion=(\d)")

latest = {"rssi": None, "dev": None, "sd": None, "esp": None}
latest_t = 0.0
lock = threading.Lock()
stop = False


def open_serial():
    from serial.tools import list_ports
    ser = serial.Serial()
    ser.port = PORT
    ser.baudrate = 115200
    ser.timeout = 0.5
    ser.dtr = False   # do not reset the board when opening the port
    ser.rts = False
    try:
        ser.open()
    except Exception as e:
        ports = [p.device for p in list_ports.comports()]
        sys.exit(f"\nCANNOT OPEN SERIAL PORT {PORT}: {e}\n"
                 f"Ports I can see: {ports}\n"
                 "Quit Arduino IDE (Cmd+Q) and run again, e.g.  python3 record.py /dev/cu.usbserial-XXXX")
    return ser


def reader(ser):
    global latest_t
    while not stop:
        try:
            line = ser.readline().decode(errors="ignore").strip()
        except Exception:
            break
        m = LINE.search(line)
        if m:
            with lock:
                latest.update(rssi=float(m.group(1)), dev=float(m.group(3)),
                              sd=float(m.group(4)), esp=int(m.group(5)))
                latest_t = time.time()
    ser.close()


ser = open_serial()
threading.Thread(target=reader, args=(ser,), daemon=True).start()

cap = cv2.VideoCapture(CAM)
if not cap.isOpened():
    sys.exit("Cannot open camera. Allow Terminal in System Settings > Privacy & Security > Camera.")
ok, frame = cap.read()
if not ok:
    sys.exit("Camera opened but returned no frame.")
h, w = frame.shape[:2]
out = cv2.VideoWriter(base + ".mp4", cv2.VideoWriter_fourcc(*"mp4v"), FPS, (w, h))

csv_file = open(base + ".csv", "w", newline="")
wr = csv.writer(csv_file)
wr.writerow(["t", "label", "cam_motion", "rssi", "dev", "sd", "esp_motion", "sensor_age_s"])

KEYS = {ord("s"): "still", ord("w"): "walk", ord("v"): "wave", ord("e"): "empty", ord("n"): "none", ord("o"): "other"}
label = "none"
t0 = time.time()
cur_sec = 0
acc = []
prev = None

warned = False
print(f"Recording to {base}.csv / .mp4 ... press q in the video window to stop.")
while True:
    loop_start = time.time()
    ok, frame = cap.read()
    if not ok:
        break

    gray = cv2.GaussianBlur(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (21, 21), 0)
    if prev is not None:
        diff = cv2.absdiff(prev, gray)
        acc.append(float((diff > 25).mean()))   # fraction of pixels that changed
    prev = gray

    now = time.time()
    sec = int(now - t0)
    if sec != cur_sec:
        with lock:
            snap = dict(latest)
            age = now - latest_t if latest_t else -1
        cam = sum(acc) / len(acc) if acc else 0.0
        wr.writerow([cur_sec, label, f"{cam:.5f}",
                     "" if snap["rssi"] is None else snap["rssi"],
                     "" if snap["dev"] is None else snap["dev"],
                     "" if snap["sd"] is None else snap["sd"],
                     "" if snap["esp"] is None else snap["esp"],
                     f"{age:.1f}"])
        csv_file.flush()
        acc = []
        cur_sec = sec

    with lock:
        esp = latest["esp"]
        sd = latest["sd"]
    if sd is None and sec >= 6:
        cv2.putText(frame, "NO SENSOR DATA - check serial", (10, 90),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 255), 2)
        if not warned:
            print("WARNING: no sensor lines received yet. Is the ESP32 printing rssi= lines?")
            warned = True
    cv2.putText(frame, f"t={sec}s  label={label}", (10, 28),
                cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
    cv2.putText(frame, f"ESP32 motion={esp}  sd={sd}", (10, 58),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 200, 255), 2)
    out.write(frame)
    cv2.imshow("Ghost Sense recorder (s/w/v/e/n, q=quit)", frame)

    k = cv2.waitKey(1) & 0xFF
    if k == ord("q"):
        break
    if k in KEYS:
        label = KEYS[k]
        print(f"[{sec}s] label -> {label}")

    time.sleep(max(0.0, 1.0 / FPS - (time.time() - loop_start)))

stop = True
cap.release()
out.release()
csv_file.close()
cv2.destroyAllWindows()
print("Saved:", base + ".csv", "and", base + ".mp4")
