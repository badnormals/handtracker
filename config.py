"""
Central config for the hand-tracking sculpt controller.
Everything you'll want to tune lives here. Edit and re-run.
"""

# ---- Model -------------------------------------------------------------
MODEL_PATH = "hand_landmarker.task"  # see README for the one-line download

# ---- Camera ------------------------------------------------------------
CAM_INDEX = 0            # int = system camera index, OR a stream URL string.
                         #   Run  python list_cameras.py  to find your phone's
                         #   index (e.g. iPhone Continuity Camera is often 1).
                         #   For an IP-camera app, use the URL instead, e.g.
                         #   CAM_INDEX = "http://192.168.1.50:4747/video"
FRAME_WIDTH = 1280
FRAME_HEIGHT = 720
MIRROR = True            # flip horizontally so hand-right == cursor-right
DOWNSCALE = 1.0          # 0-1: fraction of captured res fed to the tracker.
                         # NOTE: this barely affects FPS -- MediaPipe resizes
                         # to the model's fixed input size internally, so
                         # inference cost is constant.

# ---- Tracker performance ----
USE_GPU = False          # try the GPU (falls back to CPU if the
                         # platform doesn't support it). Can make inference faster.
                         # WARNING (macOS): Metal leaks memory, so shrink
                         # DOWNSCALE to slow the leak. Use GPU 
                         # if you get massive python processes in the activity monitor

# ---- Safety / output ---------------------------------------------------
DRY_RUN = False          # True = detect & print only, never touch the cursor/buttons
PROFILE = False          # True = show per-stage timing (inference vs cursor) in
                         # the readout, to find what's eating your frame budget
PRINT_HZ = 8             # how often per second to refresh the live readout line

# ---- Cursor (relative movement + clutch) -------------------------------
CURSOR_MODE = "absolute" # "absolute" = graphics-tablet feel: hand position maps
                         #   directly to screen position.
                         # "relative" = trackpad feel: hand deltas nudge the cursor.
EDGE_PADDING = 0.2      # absolute mode only: hand in [pad, 1-pad] of the frame
                         #   spans the FULL screen; outside that clamps to the
                         #   edge. Lets you reach screen edges (and act there)
                         #   without shoving your hand to the camera border.
SCREEN_W = 3840          # absolute mapping needs your screen size, in the
SCREEN_H = 1080          #   cursor's coordinate space. None = auto-detect via
                         #   screeninfo. If the cursor only reaches part of the
                         #   screen or overshoots (e.g. macOS Retina scaling),
                         #   set these to your logical resolution (e.g. 1512 / 982).
CURSOR_GAIN = 2500.0     # relative mode only: normalized-delta -> pixels.
DEADZONE = 0.0015        # relative mode only: ignore per-frame jitter below this

# ---- Output thread -----------------------------------------------------
# All OS input calls run on a worker thread so they never block tracking
# (input emulation is heavy on macOS -- inline it halves your tracking FPS).
OUTPUT_PERIOD = 1 / 120  # worker loop pacing (s). The library's own per-call cost
                         # may cap the real output rate below this; that's fine.
EASE_TAU = 0.0           # absolute mode: 0 = cursor snaps straight to target.
                         # > 0 (try 0.03) glides toward it between tracking
                         # frames, smoothing a low / uneven tracking FPS.
SETTLE_FRAMES = 3        # suppress cursor for N frames after a gesture change,
                         # killing the twitch when a fist closes / a pinch forms

# ---- Modifier re-press (Shift-to-pan during orbit) ---------------------
# Blender picks orbit vs pan at the instant the middle button goes DOWN, from
# the modifiers held at that moment -- it does not switch mid-drag. So pressing
# Shift while already orbiting does nothing. With this on, a keyboard watcher
# (needs pynput) detects the modifier change and lifts + re-presses the held
# button so Blender re-decides the mode -> pan. Per-action opt-in via the
# "repress_on_modifier" key below (deliberately NOT on sculpt: re-pressing
# would split a brush stroke in two).
REPRESS_ON_MODIFIER = True
DEBUG_MODIFIERS = False   # True = print each modifier key event the watcher sees.
                         # If you press Shift and NOTHING prints, pynput isn't
                         # receiving events -> grant macOS Input Monitoring
                         # permission (separate from Accessibility) to your
                         # terminal / Python, then restart.

# ---- One Euro filter (per signal) --------------------------------------
# Cursor smoothing lives in EURO_POS. To reduce smoothing (crisper sculpting):
#   raise min_cutoff -> less smoothing on slow/precise moves
#   raise beta       -> less lag during fast strokes
# To smooth more, push them back toward min_cutoff=1.0 / beta=0.0.
EURO_POS = dict(min_cutoff=2.5, beta=0.12, d_cutoff=1.0)    # cursor anchor
EURO_PINCH = dict(min_cutoff=2.0, beta=0.01, d_cutoff=1.0)  # pinch distance (detection only)

# Bypass the filters entirely to feel the raw, unfiltered ceiling.
SMOOTH_CURSOR = True     # False = feed RAW palm position: zero lag, but jittery
                         #   at rest. The honest reactivity test for sculpting.
SMOOTH_PINCH = False      # False = feed RAW pinch distance to detection.

# ---- Gesture thresholds (TUNE THESE using the live readout) ------------
# Pinch uses hysteresis: enter when below ON, leave when above OFF.
PINCH_ON = 0.25          # normalized thumb-index tip distance to ENTER pinch
PINCH_OFF = 0.3         # normalized distance to LEAVE pinch
OPEN_MIN_FINGERS = 1     # >= this many extended fingers -> open hand
                         # (1 means: anything but a firmly closed hand is "open")
FIST_MAX_FINGERS = 0     # <= this many extended fingers -> fist (all curled)
DEBOUNCE_FRAMES = 2      # a gesture must persist this many frames to commit

# ---- Action table ------------------------------------------------------
# Map each ACTION to what the mouse does while it is active:
#   buttons:   mouse buttons held down for the duration of the action
#   modifiers: keyboard modifiers held down (e.g. "shift" for Blender pan)
#   cursor:    "move"   -> apply relative hand motion to the cursor
#              "frozen" -> cursor stays put (clutch); hand repositions freely
#   repress_on_modifier (optional): True -> lift+re-press this action's buttons
#              when a modifier key changes, so Blender re-reads it (Shift while
#              orbiting -> pan). Leave OFF for sculpt or it splits the stroke.
#
# Note: neutral moves the cursor too, so you can aim before engaging an action
# (e.g. position the pointer, then fist to start orbiting from there). "frozen"
# is still available if you ever want a true clutch state on some gesture.
#
# Blender viewport reference (for when you wire it up):
#   middle-drag = orbit,  shift+middle = pan,  ctrl+middle = zoom
ACTIONS = {
    "neutral": {"buttons": [],         "modifiers": [], "cursor": "move"},
    "orbit":   {"buttons": ["middle"], "modifiers": [], "cursor": "move",
                "repress_on_modifier": True},
    "sculpt":  {"buttons": ["left"],   "modifiers": [], "cursor": "move"},
}

# Map detected GESTURE -> ACTION name above. Swap these freely to remap.
GESTURE_TO_ACTION = {
    "open_hand": "neutral",
    "fist":      "orbit",
    "pinch":     "sculpt",
}
