"""Threaded control backend (pynput).

pynput drives BOTH mouse and keyboard, cross-platform: Windows, macOS, and
Linux under X11 (Wayland is unsupported -- same limitation as pyautogui). It's
lighter per call than pyautogui (better cursor latency on macOS) and -- key for
us -- it has no "failsafe corner" behaviour. pyautogui raises when the cursor
sits in a screen corner, which is fatal for absolute/edge mapping: parking the
cursor in a corner at a frame edge would throw and silently kill the worker
thread, freezing the cursor while gestures kept being detected.

All OS calls happen on one worker thread; the tracking thread only writes
lightweight target state. The worker body is wrapped in try/except so a stray
error logs instead of killing the thread.

Interface (tracking thread, all non-blocking):
    set_action(name) / set_target_norm(x, y) / add_relative(dx, dy)
    clear_target() / cleanup()
"""
import math
import threading
import time

import config

try:
    from pynput.mouse import Controller as _Mouse, Button as _Button
    from pynput import keyboard as _kbd
    _PYNPUT = True
except Exception as e:
    _PYNPUT = False
    print(f"[control] pynput unavailable ({e}); forcing DRY_RUN.")

if _PYNPUT:
    _BUTTONS = {"left": _Button.left, "right": _Button.right,
                "middle": _Button.middle}
    _MODS = {"shift": _kbd.Key.shift, "ctrl": _kbd.Key.ctrl,
             "alt": _kbd.Key.alt, "cmd": _kbd.Key.cmd}
    _MOD_WATCH = {
        _kbd.Key.shift, _kbd.Key.shift_l, _kbd.Key.shift_r,
        _kbd.Key.ctrl, _kbd.Key.ctrl_l, _kbd.Key.ctrl_r,
        _kbd.Key.alt, _kbd.Key.alt_l, _kbd.Key.alt_r,
        _kbd.Key.cmd, _kbd.Key.cmd_l, _kbd.Key.cmd_r,
    }
else:
    _BUTTONS, _MODS, _MOD_WATCH = {}, {}, set()


def _detect_screen():
    """Screen size for absolute mapping, in the cursor's coordinate space."""
    if config.SCREEN_W and config.SCREEN_H:
        return int(config.SCREEN_W), int(config.SCREEN_H)
    try:
        from screeninfo import get_monitors
        mons = get_monitors()
        m = next((x for x in mons if getattr(x, "is_primary", False)), mons[0])
        return int(m.width), int(m.height)
    except Exception:
        print("[control] couldn't auto-detect screen size; set SCREEN_W / "
              "SCREEN_H in config.py. Falling back to 1920x1080.")
        return 1920, 1080


class Controller:
    def __init__(self):
        self.dry = config.DRY_RUN or not _PYNPUT
        self.screen_w, self.screen_h = _detect_screen()
        self._mouse = _Mouse() if (_PYNPUT and not self.dry) else None
        self._kbdc = _kbd.Controller() if (_PYNPUT and not self.dry) else None

        # worker-owned state
        self.active = None
        self._held_buttons = []
        self._held_mods = []
        self._cur = None             # eased current cursor position (pixels)

        # shared state (guarded by _lock)
        self._lock = threading.Lock()
        self._desired_action = "neutral"
        self._target = None          # absolute target in pixels, or None = hold
        self._pending_rel = [0.0, 0.0]
        self._repress = False

        self._running = True
        self._thread = threading.Thread(target=self._worker, daemon=True)
        self._thread.start()

        # Keyboard watcher: re-press a held button when a modifier changes, so
        # Blender re-reads it (Shift during orbit -> pan).
        self._kb_listener = None
        if config.REPRESS_ON_MODIFIER and _PYNPUT and not self.dry:
            self._kb_listener = _kbd.Listener(on_press=self._on_mod,
                                              on_release=self._on_mod)
            self._kb_listener.daemon = True
            self._kb_listener.start()
        elif config.REPRESS_ON_MODIFIER and not _PYNPUT:
            print("[control] REPRESS_ON_MODIFIER needs pynput; skipping.")

    # ---- main-thread API (cheap, non-blocking) -------------------------
    def set_action(self, name):
        with self._lock:
            self._desired_action = name

    def _map(self, x_norm, y_norm):
        """Normalized hand pos -> screen pixels, with edge padding + clamp."""
        pad = config.EDGE_PADDING
        span = max(1e-6, 1.0 - 2.0 * pad)
        nx = min(1.0, max(0.0, (x_norm - pad) / span))
        ny = min(1.0, max(0.0, (y_norm - pad) / span))
        return nx * (self.screen_w - 1), ny * (self.screen_h - 1)

    def set_target_norm(self, x_norm, y_norm):
        sx, sy = self._map(x_norm, y_norm)
        with self._lock:
            self._target = (sx, sy)

    def add_relative(self, dx_norm, dy_norm):
        with self._lock:
            self._pending_rel[0] += dx_norm * config.CURSOR_GAIN
            self._pending_rel[1] += dy_norm * config.CURSOR_GAIN

    def clear_target(self):
        """No hand: stop driving the cursor entirely so it's free to move."""
        with self._lock:
            self._target = None
            self._pending_rel = [0.0, 0.0]

    def _on_mod(self, key):
        """Keyboard-listener callback: flag a re-press on any modifier change."""
        if key in _MOD_WATCH:
            if config.DEBUG_MODIFIERS:
                print(f"\n[mod] {key} -> re-press flagged")
            with self._lock:
                self._repress = True

    # ---- worker thread (the only one that calls pynput) ----------------
    def _press(self, spec):
        for m in spec["modifiers"]:
            if not self.dry and m in _MODS:
                self._kbdc.press(_MODS[m])
            self._held_mods.append(m)
        for b in spec["buttons"]:
            if not self.dry and b in _BUTTONS:
                self._mouse.press(_BUTTONS[b])
            self._held_buttons.append(b)

    def _release(self):
        for b in self._held_buttons:
            if not self.dry and b in _BUTTONS:
                self._mouse.release(_BUTTONS[b])
        for m in self._held_mods:
            if not self.dry and m in _MODS:
                self._kbdc.release(_MODS[m])
        self._held_buttons = []
        self._held_mods = []

    def _apply_action(self, name):
        self._release()
        self._press(config.ACTIONS[name])
        self.active = name

    def _reapply_buttons(self):
        """Lift + re-press held buttons so the app re-reads the live modifier
        state (the user's physical modifier stays down throughout)."""
        if self.dry or not self._held_buttons:
            return
        for b in self._held_buttons:
            if b in _BUTTONS:
                self._mouse.release(_BUTTONS[b])
        for b in self._held_buttons:
            if b in _BUTTONS:
                self._mouse.press(_BUTTONS[b])

    def _worker(self):
        last = time.time()
        while self._running:
            try:
                now = time.time()
                dt = now - last
                last = now

                with self._lock:
                    desired = self._desired_action
                    target = self._target
                    rel = self._pending_rel
                    self._pending_rel = [0.0, 0.0]
                    repress = self._repress
                    self._repress = False

                if desired != self.active:
                    self._apply_action(desired)
                elif (repress and self.active is not None
                      and config.ACTIONS[self.active].get("repress_on_modifier")):
                    self._reapply_buttons()

                if config.CURSOR_MODE == "absolute":
                    if target is None:
                        self._cur = None      # no hand: don't drive; re-sync later
                    elif not self.dry:
                        if self._cur is None:
                            p = self._mouse.position
                            self._cur = [float(p[0]), float(p[1])]
                        # EASE_TAU = 0 -> snap; > 0 -> glide toward target.
                        tau = max(1e-3, config.EASE_TAU)
                        a = 1.0 - math.exp(-dt / tau)
                        self._cur[0] += (target[0] - self._cur[0]) * a
                        self._cur[1] += (target[1] - self._cur[1]) * a
                        self._mouse.position = (int(self._cur[0]),
                                                int(self._cur[1]))
                else:  # relative
                    if (rel[0] or rel[1]) and not self.dry:
                        self._mouse.move(int(rel[0]), int(rel[1]))
            except Exception as e:
                # Never let one bad call kill the worker silently.
                print(f"\n[control] worker error: {e}")
            time.sleep(config.OUTPUT_PERIOD)  # pace + yield the GIL to tracking

    def cleanup(self):
        self._running = False
        if self._thread.is_alive():
            self._thread.join(timeout=1.0)
        if self._kb_listener is not None:
            self._kb_listener.stop()
        self._release()  # worker stopped -> safe to call from main thread
