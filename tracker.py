"""
Hand-tracking sculpt controller -- Step 1: tracking + gesture detection.

Runs your webcam, detects neutral / orbit / sculpt gestures, prints what it
sees, and moves the cursor with relative motion + clutch. No Blender yet.

Gestures (remap in config.py):
    open hand -> neutral  (cursor FROZEN; reposition your hand freely = clutch)
    fist      -> orbit    (cursor moves)
    pinch     -> sculpt   (cursor moves)

Quit: press q in the camera window, or Ctrl-C in the terminal.
Tip:  set DRY_RUN=True in config.py to watch detection without the cursor moving.
"""
import os
import sys
import time
import urllib.request

import cv2
import mediapipe as mp
from mediapipe.tasks import python
from mediapipe.tasks.python import vision

import config
from one_euro import OneEuro, OneEuroVec
from gestures import measure, classify, palm_center, Debouncer
from control import Controller

_MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
    "hand_landmarker/float16/1/hand_landmarker.task"
)


def _ensure_model():
    """Download the MediaPipe model on first run if it's missing.

    The model is a ~7 MB binary asset, intentionally not committed to the repo.
    Downloads to a temp file and renames on success, so an interrupted download
    never leaves a corrupt model in place. Falls back to manual instructions.
    """
    path = config.MODEL_PATH
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return

    print(f"[tracker] model '{path}' not found; downloading (~7 MB)...")
    tmp = path + ".part"

    def _progress(blocks, block_size, total):
        if total > 0:
            pct = min(100, blocks * block_size * 100 // total)
            sys.stdout.write(f"\r[tracker] downloading model: {pct:3d}%")
            sys.stdout.flush()

    try:
        urllib.request.urlretrieve(_MODEL_URL, tmp, _progress)
        sys.stdout.write("\n")
        if os.path.getsize(tmp) < 100_000:        # real file is several MB
            raise OSError("downloaded file is implausibly small")
        os.replace(tmp, path)                     # atomic rename on success
        print(f"[tracker] model saved to {path}")
    except Exception as e:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
        sys.exit(
            f"[tracker] couldn't download the model ({e}).\n"
            f"Download it manually:\n  curl -L -o {path} \\\n    {_MODEL_URL}"
        )


def make_landmarker():
    _ensure_model()
    base_kwargs = dict(model_asset_path=config.MODEL_PATH)
    if config.USE_GPU:
        base_kwargs["delegate"] = python.BaseOptions.Delegate.GPU

    def _build(bk):
        opts = vision.HandLandmarkerOptions(
            base_options=python.BaseOptions(**bk),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=1,
            min_hand_detection_confidence=0.5,
            min_hand_presence_confidence=0.5,
            min_tracking_confidence=0.5,
        )
        return vision.HandLandmarker.create_from_options(opts)

    try:
        lm = _build(base_kwargs)
        gpu = bool(config.USE_GPU)
        print(f"[tracker] delegate: {'GPU' if gpu else 'CPU'}")
        return lm, gpu
    except Exception as e:
        if config.USE_GPU:
            print(f"[tracker] GPU delegate failed ({e}); falling back to CPU.")
            base_kwargs.pop("delegate", None)
            return _build(base_kwargs), False
        raise


def open_capture(src):
    """Open an int camera index or a stream URL string.

    On macOS we request the AVFoundation backend for indexed cameras, which is
    what makes Continuity Camera / virtual-cam apps show up reliably. A string
    source (RTSP/HTTP) is passed through for IP-camera apps.
    """
    if isinstance(src, str):
        return cv2.VideoCapture(src)
    backend = cv2.CAP_AVFOUNDATION if sys.platform == "darwin" else cv2.CAP_ANY
    return cv2.VideoCapture(src, backend)


def main():
    landmarker, gpu_active = make_landmarker()

    cap = open_capture(config.CAM_INDEX)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, config.FRAME_WIDTH)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, config.FRAME_HEIGHT)
    if not cap.isOpened():
        sys.exit(
            f"Could not open camera source {config.CAM_INDEX!r}.\n"
            "Run  python list_cameras.py  to see available indices, and make "
            "sure Terminal has Camera permission (System Settings > Privacy)."
        )

    pos_filt = OneEuroVec(2, **config.EURO_POS)
    pinch_filt = OneEuro(**config.EURO_PINCH)
    debounce = Debouncer(config.DEBOUNCE_FRAMES)
    ctrl = Controller()

    prev_anchor = None
    settle = 0
    last_t = time.time()
    last_print = 0.0
    last_ts_ms = -1
    fps = 0.0
    infer_ema = 0.0
    cursor_ema = 0.0
    start = time.time()

    print(f"[tracker] running. DRY_RUN={ctrl.dry}. "
          f"q in window or Ctrl-C to quit.\n")

    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                continue
            if config.MIRROR:
                frame = cv2.flip(frame, 1)

            now = time.time()
            dt = now - last_t
            last_t = now
            fps = 0.9 * fps + 0.1 * (1.0 / dt if dt > 0 else 0.0)

            # The Metal GPU backend can't ingest 3-channel SRGB; it needs RGBA.
            # CPU is happy with the cheaper 3-channel SRGB.
            if gpu_active:
                conv = cv2.cvtColor(frame, cv2.COLOR_BGR2RGBA)
                fmt = mp.ImageFormat.SRGBA
            else:
                conv = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                fmt = mp.ImageFormat.SRGB
            ds = max(0.05, min(1.0, config.DOWNSCALE))
            if ds < 1.0:
                conv = cv2.resize(conv, None, fx=ds, fy=ds,
                                  interpolation=cv2.INTER_AREA)
            mp_img = mp.Image(image_format=fmt, data=conv)
            ts_ms = int((now - start) * 1000)
            if ts_ms <= last_ts_ms:          # must be strictly increasing
                ts_ms = last_ts_ms + 1
            last_ts_ms = ts_ms
            _t_inf = time.perf_counter()
            result = landmarker.detect_for_video(mp_img, ts_ms)
            infer_ema = 0.9 * infer_ema + 0.1 * (time.perf_counter() - _t_inf) * 1000

            action = "neutral"
            readout = "no hand"
            cursor_ms = 0.0

            if result.hand_landmarks:
                lm = result.hand_landmarks[0]
                meas = measure(lm)
                if config.SMOOTH_PINCH:
                    meas["pinch_d"] = pinch_filt(meas["pinch_d"], dt)

                was_pinching = (debounce.committed == "pinch")
                raw = classify(meas, was_pinching)
                gesture, changed = debounce.update(raw)
                action = config.GESTURE_TO_ACTION[gesture]

                if config.SMOOTH_CURSOR:
                    ax, ay = pos_filt(list(palm_center(lm)), dt)
                else:
                    ax, ay = palm_center(lm)

                if changed:
                    settle = config.SETTLE_FRAMES  # ignore the transition twitch

                spec = config.ACTIONS[action]
                _t_cur = time.perf_counter()
                if spec["cursor"] == "move" and settle == 0:
                    if config.CURSOR_MODE == "absolute":
                        ctrl.set_target_norm(ax, ay)
                    elif prev_anchor is not None:
                        dx = ax - prev_anchor[0]
                        dy = ay - prev_anchor[1]
                        if abs(dx) < config.DEADZONE:
                            dx = 0.0
                        if abs(dy) < config.DEADZONE:
                            dy = 0.0
                        ctrl.add_relative(dx, dy)
                cursor_ms += (time.perf_counter() - _t_cur) * 1000

                prev_anchor = (ax, ay)        # tracked every frame (relative clutch)
                if settle > 0:
                    settle -= 1

                readout = (f"now={(raw or '...'):<9} held={gesture:<9} "
                           f"{action:<8} ext={meas['n_ext']} "
                           f"pinch={meas['pinch_d']:.2f}")
                if changed:
                    print(f"\n[change] {gesture} -> {action}")
            else:
                prev_anchor = None            # lost hand: don't jump on return
                ctrl.clear_target()           # and stop controlling the cursor

            _t_sa = time.perf_counter()
            ctrl.set_action(action)
            cursor_ms += (time.perf_counter() - _t_sa) * 1000
            cursor_ema = 0.9 * cursor_ema + 0.1 * cursor_ms

            if now - last_print > 1.0 / config.PRINT_HZ:
                prof = (f"  [infer={infer_ema:4.1f}ms cursor={cursor_ema:4.1f}ms]"
                        if config.PROFILE else "")
                sys.stdout.write(f"\r{readout}  | {fps:4.0f} fps{prof}   ")
                sys.stdout.flush()
                last_print = now

            cv2.putText(frame, readout, (10, 30),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
            # tracking fps, top-right corner (right-aligned)
            fps_text = f"{fps:.0f} fps"
            (tw, _th), _b = cv2.getTextSize(
                fps_text, cv2.FONT_HERSHEY_SIMPLEX, 0.7, 2)
            cv2.putText(frame, fps_text, (frame.shape[1] - tw - 10, 30),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
            cv2.imshow("hand tracker (q to quit)", frame)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
    except KeyboardInterrupt:
        pass
    finally:
        ctrl.cleanup()
        cap.release()
        cv2.destroyAllWindows()
        print("\n[tracker] stopped.")


if __name__ == "__main__":
    main()
