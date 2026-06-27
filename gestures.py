"""Gesture classification from MediaPipe hand landmarks + debouncing.

MediaPipe Hands landmark indices (21 points):
    0  wrist
    4  thumb tip
    5  index  MCP   6 PIP    8 index  tip
    9  middle MCP  10 PIP   12 middle tip
   13  ring   MCP  14 PIP   16 ring   tip
   17  pinky  MCP  18 PIP   20 pinky  tip
"""
import math
import config

WRIST = 0
THUMB_TIP = 4
INDEX_TIP = 8
MIDDLE_MCP = 9
FINGERS = {                  # name: (tip, pip)
    "index":  (8, 6),
    "middle": (12, 10),
    "ring":   (16, 14),
    "pinky":  (20, 18),
}
MCPS = [5, 9, 13, 17]


def _dist(a, b):
    return math.hypot(a.x - b.x, a.y - b.y)


def palm_center(lm):
    """Stable cursor anchor: mean of wrist + the four MCP knuckles.

    Using a fingertip would make the cursor lurch every time a finger curls
    to form a gesture. The palm center barely moves between gestures, so the
    cursor stays put when you only change pose.
    """
    pts = [lm[WRIST]] + [lm[i] for i in MCPS]
    return (sum(p.x for p in pts) / len(pts),
            sum(p.y for p in pts) / len(pts))


def _hand_scale(lm):
    """Reference length for normalization: wrist -> middle MCP."""
    return max(_dist(lm[WRIST], lm[MIDDLE_MCP]), 1e-6)


def measure(lm):
    """Raw measurements used both for classification and the live readout."""
    scale = _hand_scale(lm)
    extended = {}
    for name, (tip, pip) in FINGERS.items():
        # Rotation-invariant: a finger is extended if its tip is farther from
        # the wrist than its PIP joint is. Curl the finger and the tip comes
        # back toward the palm, flipping this.
        extended[name] = _dist(lm[tip], lm[WRIST]) > _dist(lm[pip], lm[WRIST])
    return {
        "n_ext": sum(extended.values()),
        "extended": extended,
        "pinch_d": _dist(lm[THUMB_TIP], lm[INDEX_TIP]) / scale,
    }


def classify(meas, was_pinching):
    """Map measurements -> raw gesture name, or None if ambiguous.

    Pinch is checked first and gets hysteresis (separate enter/leave
    thresholds) so it doesn't flicker at the boundary.

    The `n_ext >= 1` guard separates pinch from a fist: in a fist the thumb
    and index tips can also end up close together, but every finger is curled
    (n_ext == 0). A control pinch keeps the other fingers extended. So keep
    middle/ring/pinky out when you pinch -- a fully closed pinch reads as fist.
    """
    pinch_thresh = config.PINCH_OFF if was_pinching else config.PINCH_ON
    if meas["pinch_d"] < pinch_thresh and meas["n_ext"] >= 1:
        return "pinch"
    if meas["n_ext"] >= config.OPEN_MIN_FINGERS:
        return "open_hand"
    if meas["n_ext"] <= config.FIST_MAX_FINGERS:
        return "fist"
    return None  # in-between -> caller holds the previous committed gesture


class Debouncer:
    """Commit a new gesture only after it persists for DEBOUNCE_FRAMES frames.

    Finger-count detection flickers during transitions (one->two passes
    through ambiguous frames). This requires stability before switching,
    so you don't get accidental clicks or mode flips mid-transition.
    """

    def __init__(self, frames, initial="open_hand"):
        self.frames = frames
        self.committed = initial
        self._cand = None
        self._count = 0

    def update(self, raw):
        """Returns (committed_gesture, changed_this_frame)."""
        if raw is None or raw == self.committed:
            self._cand = None
            self._count = 0
            return self.committed, False
        if raw == self._cand:
            self._count += 1
        else:
            self._cand = raw
            self._count = 1
        if self._count >= self.frames:
            self.committed = raw
            self._cand = None
            self._count = 0
            return self.committed, True
        return self.committed, False
