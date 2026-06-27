# Hand-tracking sculpt controller — Step 1 (tracking only)

Detects three gestures from your webcam, prints what it sees, and moves the
cursor with relative motion + clutch. No Blender yet — this step is purely to
verify how well detection works and to tune thresholds for your hand/camera.

| Gesture   | Action  | Cursor                                          |
|-----------|---------|-------------------------------------------------|
| open hand | neutral | moves (aim the pointer, no buttons held)        |
| fist      | orbit   | moves + holds middle button                     |
| pinch     | sculpt  | moves + holds left button                       |

Neutral moves the cursor so you can position it first, then fist to start
orbiting from exactly where the pointer sits. There's no frozen state now, so
to "clutch" (reposition your hand without dragging the cursor) just lift your
hand out of the camera view and bring it back — re-entry doesn't jump.

## Setup

```bash
pip install -r requirements.txt

# Download the MediaPipe model once (into this folder):
curl -L -o hand_landmarker.task \
  https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task
```

## Run

```bash
python tracker.py
```

A camera window opens with a live readout. Quit with `q` in the window or
Ctrl-C in the terminal.

**First run tip:** set `DRY_RUN = True` in `config.py`. Detection still prints,
but the cursor won't move — so you can calibrate without the pointer flying
around. Flip it back to `False` once the gestures read cleanly.

## Using a different camera (e.g. your phone)

`CAM_INDEX` in `config.py` is either an integer system-camera index or a stream
URL string. To use your phone:

- **iPhone (easiest):** Continuity Camera is built in (iPhone XR+/iOS 16+, macOS
  Ventura+). Bring the phone near the Mac or plug it in and it becomes a normal
  camera — no app needed, and the image quality helps tracking.
- **Virtual-cam app:** Camo / EpocCam (iPhone) or DroidCam / iVCam (Android)
  present the phone as a regular webcam.
- **Network stream:** an IP-camera app gives you a URL — put it straight in
  `CAM_INDEX`, e.g. `CAM_INDEX = "http://192.168.1.50:4747/video"`.

For the first two, find the index with:

```bash
python list_cameras.py          # lists indices 0-5 that open, with resolutions
python list_cameras.py 1        # opens index 1 in a window so you can confirm
```

OpenCV can't name cameras, only number them — the built-in is usually 0 and the
phone is often 1 — so the preview is how you tell which is which. Set the winning
number as `CAM_INDEX`. (macOS: Terminal needs Camera permission under System
Settings > Privacy & Security.)

## Cursor modes (`CURSOR_MODE` in config.py)

- **`"absolute"`** (default) — graphics-tablet feel: your hand position maps
  straight to a screen position. `EDGE_PADDING` (default 0.05) means the central
  90% of the camera frame spans the whole screen, and the outer 5% clamps to the
  edges — so you can reach and act on screen borders without shoving your hand to
  the frame edge where tracking gets unreliable.
- **`"relative"`** — trackpad feel: hand deltas nudge the cursor (`CURSOR_GAIN`,
  `DEADZONE`). Clutch by lifting your hand out of frame.

## A note on tracking speed

Lowering `DOWNSCALE` won't raise your FPS much: MediaPipe resizes the input to
the model's fixed tensor size internally, so inference cost is roughly constant
regardless of input resolution. The real lever is `USE_GPU = True` (tries the
GPU delegate, falls back to CPU if unsupported — availability varies by
platform). On CPU, ~15-25 fps is normal for this model. The FPS dipping when
you lose/re-acquire the hand is MediaPipe re-running the heavier palm detector;
once a hand is locked it only runs the cheaper landmark tracker.

**Output is threaded.** Every OS input call (cursor + buttons + modifiers) runs
on a background worker, because input emulation is heavy on macOS — calling it inline on
the tracking loop roughly halves your FPS the moment a hand appears. The
tracking thread only writes cheap target state. Verify with `PROFILE = True`:
`cursor=` should sit near 0ms on the main thread. `OUTPUT_PERIOD` paces the
worker; `EASE_TAU` (0 = snap, e.g. 0.03 = glide) smooths the cursor between
tracking frames, which is the cheap way to make a low/uneven tracking FPS feel
smooth. Input goes through **pynput** (mouse + keyboard, cross-platform), which
is lighter than pyautogui and has no failsafe-corner behaviour (pyautogui raises
when the cursor enters a screen corner — fatal for absolute/edge mapping).

## Reading the output

```
now=fist     held=open_hand neutral  ext=0 pinch=0.48  |  18 fps
```

- `now`  = gesture detected **this frame** (instantaneous, raw)
- `held` = gesture currently **committed** by the debouncer (drives the action)
- During a quick pose switch `now` and `held` differ for a few frames — that's
  the debounce window, not a bug. Hold still and they agree.
- `ext` = extended finger count, `pinch` = normalized thumb-index distance

## Tuning (in `config.py`)

- **Pinch not triggering / triggering too eagerly** → adjust `PINCH_ON` /
  `PINCH_OFF`. Make a pinch and an open hand, note the two `pinch` values, and
  put `PINCH_ON` between them (with `PINCH_OFF` a bit higher for hysteresis).
- **Fist read as pinch** → keep middle/ring/pinky extended when you pinch (a
  fully closed pinch is indistinguishable from a fist by design — both curl
  every finger). If your open-hand fist still misreads, lower `PINCH_ON`.
- **Tracking too slow / jaggy** → lower `DOWNSCALE` (e.g. 0.5 → 0.35). Watch
  the `fps` number top-right of the preview as you adjust. If fps barely moves
  when you drop `DOWNSCALE`, you're not inference-limited and a faster camera
  won't help either; if it climbs, you were CPU-bound and this is your lever.
- **Cursor too fast/slow** → `CURSOR_GAIN`.
- **Jitter at rest** → raise `EURO_POS["min_cutoff"]` slightly; **laggy when
  moving fast** → raise `beta`.
- **Twitch at the start of an orbit (fist closing)** → raise `SETTLE_FRAMES`.
- **Accidental mode flips** → raise `DEBOUNCE_FRAMES`.

## Files

- `config.py` — action table + every tunable. Start here.
- `tracker.py` — main loop (capture → MediaPipe → smooth → classify → control).
- `gestures.py` — landmark→gesture classification + debouncer.
- `one_euro.py` — One Euro smoothing filter.
- `control.py` — pynput backend (cursor + button/modifier lifecycle, threaded).

## Notes / gotchas

- **macOS permissions** (System Settings > Privacy & Security): grant your
  terminal / Python **Accessibility** (to move the cursor & click) AND **Input
  Monitoring** (so the Shift-to-pan keyboard watcher receives keys). Camera
  permission too. Missing Input Monitoring = Shift-to-pan silently does nothing.
- **Linux**: needs X11; cursor control doesn't work under Wayland.
- **Absolute mapping + screen size**: set `SCREEN_W` / `SCREEN_H` in config if
  the cursor only covers part of the screen or overshoots (Retina scaling).
- The cursor anchor is the **palm center**, not a fingertip — so curling
  fingers to change gesture won't lurch the cursor.
- Clutch works because the anchor is tracked every frame but only *applied*
  in `move` states; relax to neutral, reposition, re-engage where you left off.

## Next step

`control.py` is the only file touching the OS. To target Blender's API
directly later (e.g. pinch-distance → brush pressure), write a sibling backend
with the same `set_action` / `move` / `cleanup` interface — the tracker stays
unchanged.
