"""Find your camera indices (e.g. which one is your phone).

OpenCV can only identify cameras by integer index, not by name, so the way to
tell which index is your phone is to look. Usage:

    python list_cameras.py            # list indices 0-5 that open, with sizes
    python list_cameras.py 1          # open index 1 in a window to eyeball it

On macOS, an iPhone via Continuity Camera (or apps like Camo / EpocCam) shows
up as a normal indexed camera once it's active/selected. The built-in FaceTime
camera is usually 0; the phone is often 1 (sometimes 2). Set the winning number
as CAM_INDEX in config.py. For an IP-camera app, skip this and put the stream
URL in CAM_INDEX directly.
"""
import sys

import cv2

BACKEND = cv2.CAP_AVFOUNDATION if sys.platform == "darwin" else cv2.CAP_ANY
MAX_INDEX = 6


def probe():
    print("Probing camera indices 0-5 ...\n")
    found = []
    for i in range(MAX_INDEX):
        cap = cv2.VideoCapture(i, BACKEND)
        if cap.isOpened():
            ok, frame = cap.read()
            if ok and frame is not None:
                h, w = frame.shape[:2]
                print(f"  index {i}: OPEN   {w}x{h}")
                found.append(i)
            else:
                print(f"  index {i}: opened but returned no frame")
        cap.release()

    if found:
        print(f"\nUsable indices: {found}")
        print("Eyeball one with:  python list_cameras.py <index>")
        print("Then set CAM_INDEX in config.py to the phone's index.")
    else:
        print("\nNo cameras found. On macOS, make sure the phone/app is active")
        print("and Terminal has Camera permission "
              "(System Settings > Privacy & Security > Camera).")


def preview(i):
    cap = cv2.VideoCapture(i, BACKEND)
    if not cap.isOpened():
        print(f"Index {i} won't open.")
        return
    print(f"Showing index {i}. Press q to close.")
    while True:
        ok, frame = cap.read()
        if not ok:
            print("No frame.")
            break
        cv2.putText(frame, f"camera index {i}", (10, 30),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 255, 0), 2)
        cv2.imshow("camera preview (q to quit)", frame)
        if cv2.waitKey(1) & 0xFF == ord("q"):
            break
    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    if len(sys.argv) > 1:
        preview(int(sys.argv[1]))
    else:
        probe()
