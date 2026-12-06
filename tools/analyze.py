"""
Ghost Sense analyzer: scores the detector against your keypress labels.

Usage:  python3 analyze.py                 (uses every file in ./sessions/)
        python3 analyze.py sessions/x.csv  (specific files)

Truth: walk / wave = motion, still / empty = no motion. 'none' rows are ignored.
The first SKIP seconds after each label change are ignored (you are walking
to your position and the detector holds MOTION for ~3 s after you stop).
"""
import glob
import sys

import pandas as pd

SKIP = 6
files = sys.argv[1:] or sorted(glob.glob("sessions/*.csv"))
if not files:
    sys.exit("No session files found. Run record.py first.")

parts = []
for f in files:
    d = pd.read_csv(f)
    d["session"] = f
    parts.append(d)
df = pd.concat(parts, ignore_index=True)

# sensor must be alive and fresh
df = df[df["sd"].notna() & (df["sensor_age_s"] >= 0) & (df["sensor_age_s"] < 3)]


df = df.reset_index(drop=True)
change = (df["label"] != df["label"].shift()) | (df["session"] != df["session"].shift())
df["run"] = change.cumsum()
df["since"] = df.groupby("run").cumcount()


def rates(d, col):
    pos = d[d["truth"] == 1][col]
    neg = d[d["truth"] == 0][col]
    det = pos.mean() if len(pos) else float("nan")
    fa = neg.mean() if len(neg) else float("nan")
    return det, fa, len(pos), len(neg)


def scored(d):
    d = d[d["label"].isin(["still", "empty", "walk", "wave"]) & (d["since"] >= SKIP)].copy()
    d["truth"] = d["label"].isin(["walk", "wave"]).astype(int)
    return d


# 1) How the current firmware did
s = scored(df)
det, fa, npos, nneg = rates(s, "esp_motion")
print("=== Current firmware (as logged) ===")
print(f"seconds scored: {len(s)}  (motion {npos}, no-motion {nneg})")
print(f"detection rate (motion seconds flagged):   {det:.1%}")
print(f"false-alarm rate (still/empty flagged):    {fa:.1%}")

# 2) Is the camera a trustworthy cross-check?
print("\n=== Webcam motion by label (mean fraction of changed pixels) ===")
print(s.groupby("label")["cam_motion"].agg(["mean", "max", "count"]).round(4))

# 3) Offline replay of the firmware logic on the logged rssi/sd signal.
#    policy "current": baseline only adapts while CLEAR (can latch on MOTION after a level shift)
#    policy "fixed":   baseline also follows steady signal (sd < 1.0) while in MOTION
def simulate(d, D, S, fixed):
    out = []
    for _, g in d.groupby("session", sort=False):
        base, hist, hi = None, [0] * 5, 0
        for rm, sd in zip(g["rssi"], g["sd"]):
            if base is None:
                base = rm
            dev = abs(rm - base)
            hist[hi] = int(dev > D or sd > S)
            hi = (hi + 1) % 5
            motion = sum(hist) >= 2
            if fixed:
                if sd < 1.0:
                    base += (0.10 if motion else 0.02) * (rm - base)
            elif not motion:
                base += 0.02 * (rm - base)
            out.append(int(motion))
    return out


print("\n=== Replay of firmware logic, threshold sweep ===")
rows = []
for fixed in (False, True):
    for D in [1.0, 1.5, 2.0, 3.0, 99]:
        for S in [1.0, 1.3, 1.8, 2.2, 2.6]:
            d = df.copy()
            d["esp_sim"] = simulate(d, D, S, fixed)
            det, fa, _, _ = rates(scored(d), "esp_sim")
            rows.append(("fixed" if fixed else "current", D, S, det, fa, (det + (1 - fa)) / 2))
res = pd.DataFrame(rows, columns=["policy", "dev_thr", "sd_thr", "detect", "false_alarm", "balanced_acc"])
cur = res[(res.policy == "current") & (res.dev_thr == 1.0) & (res.sd_thr == 1.8)]
print("Firmware as it is now (dev 1.0, sd 1.8, current policy):")
print(cur.round(3).to_string(index=False))
print("\nBest settings found:")
print(res.sort_values("balanced_acc", ascending=False).head(8).round(3).to_string(index=False))
print("\n(dev_thr 99 means the dev rule is switched off.)")
print("Only trust a setting if it also holds on a NEW session you did not tune on.")
