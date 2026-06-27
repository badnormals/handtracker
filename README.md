# Sculpt with your hands!

Track your hand with a camera, and use gestures to sculpt meshes in Blender!
**Open hand** is free cursor movement, **fist** orbits in the view and **pinch** sculpts with the selected brush.

## Setup on Linux / macOS
```bash
# Create a project folder and navigate to it in terminal, clone the repo
mkdir handtracker && cd handtracker && git clone https://github.com/badnormals/handtracker.git

# Create and activate a virtual environment:
python3 -m venv .venv && source .venv/bin/activate

# Install project dependencies
pip install -r requirements.txt

# Run
python tracker.py
```
## Setup on Windows

For the regular command prompt and not PowerShell.

```bash
# Create folder and enter it
mkdir handtracker & cd handtracker & git clone https://github.com/badnormals/handtracker.git

# Create and activate virtual environment
python -m venv .venv & .venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Run
python tracker.py
```


## Basic Usage

After running, a video preview opens. In the left corner you can see gestures being detected. Quit with `q` in the window or Ctrl-C in the terminal.
I tuned the defaults so it should work pretty well out of the box, if you want to change anything, open the `config.py` file, it has explanations for every parameter.


## Using a different camera

It's most convenient when the camera is not directly at the top of the screen (like laptop webcams), because your hand movements will then occlude the screen and you can't see what you're doing. External camera solves that. Here's how to use an external camera.

You need to connect your camera or phone to your computer so it's detected as a webcam. Then you can set a camera index in the `config.py`file. Set `CAM_INDEX` to 0, 1, 2, etc.

You can also use a network stream, if you wish.
`CAM_INDEX = "http://192.168.1.50:4747/video"`

Find the index with:

```bash

python  list_cameras.py  # lists indices 0-5 that open, with resolutions

python  list_cameras.py  1  # opens index 1 in a window so you can confirm

```

The built-in is usually 0 and the external (phone, camera) is often 1 — the preview is how you tell which is which. On macOS you probably have to give a camera permission to terminal as well.


## Performance

Hand tracking is pretty cheap, so using the CPU is the most foolproof way, but can still be slow on some computers.

 `USE_GPU = True` tries the GPU if compatible, and can give you a good speedup. On macOS it leaks memory so use a GPU or sculpt very fast until your RAM fills up :)

The FPS dipping when you lose/re-acquire the hand is MediaPipe re-running the heavier palm detector; once a hand is locked it only runs the cheaper landmark tracker.
  

## Reading the output

Not necessary to use, but just in case.

```

now=fist held=open_hand neutral ext=0 pinch=0.48 | 18 fps

```
-  `now` = gesture detected **this frame** (instantaneous, raw)

-  `held` = gesture currently **committed** by the debouncer (drives the action)

- During a quick pose switch `now` and `held` differ for a few frames — that's the debounce window, not a bug. Hold still and they will match.

-  `ext` = extended finger count, `pinch` = normalized thumb-index distance

  

## Troubleshooting (in `config.py`)

  

-  **Pinch not triggering / triggering too eagerly** → adjust `PINCH_ON` / `PINCH_OFF`. Make a pinch and an open hand, note the two `pinch` values, and put `PINCH_ON` between them (with `PINCH_OFF` a bit higher).

-  **Fist read as pinch** → this is mostly a perspective issue, check how the camera sees your hand and make it more expressive in camera's direction.

-  **Too inresponsive** → raise the `EURO_POS["beta"]` value

-  **Jitter at rest** → raise `EURO_POS["min_cutoff"]` slightly; **laggy when moving fast** → raise `beta`.

-  **Twitch at the start of an orbit (fist closing)** → raise `SETTLE_FRAMES`.

-  **Accidental mode changes** → raise `DEBOUNCE_FRAMES`.

-  **Cursor does not cover the whole screen**: set `SCREEN_W` / `SCREEN_H` to your monitor's resolution. '

-  **Doesn't work on Linux**: needs X11, cursor control doesn't work under Wayland.

- **Doesn't work on macOS:** (System Settings > Privacy & Security): grant your terminal **Accessibility** (to move the cursor & click) and **Input Monitoring** Camera permission too. 





