"""
gesture_control.py - Hand gesture tracking via webcam (MediaPipe HandLandmarker)
Hand acts as mouse cursor.

Gestures:
  ☝  1 finger up (index)   → Move cursor
  🤏 Pinch (thumb+index)  → Hold click and move to drag/drag (releases on unpinch)
  ✌  2 fingers up         → Scroll up
  🤟 3 fingers up         → Scroll down
  🖐  4 fingers up         → Go back (alt+left)
  🖐🖐 Both palms open     → Close gesture control
"""

import sys
import json
import math
import threading
import os
import urllib.request
import subprocess

import cv2
import numpy as np
import pyautogui

pyautogui.FAILSAFE = False
pyautogui.PAUSE = 0

SCREEN_W, SCREEN_H = pyautogui.size()

# Landmark indices
THUMB_TIP  = 4;  THUMB_IP  = 3
INDEX_TIP  = 8;  INDEX_MCP = 5
MIDDLE_TIP = 12; MIDDLE_MCP= 9
RING_TIP   = 16; RING_MCP  = 13
PINKY_TIP  = 20; PINKY_MCP = 17


def _dist(a, b) -> float:
    return math.hypot(a.x - b.x, a.y - b.y)

def _up(lm, tip, mcp) -> bool:
    return lm[tip].y < lm[mcp].y


def _download_model_if_needed(model_path):
    if not os.path.exists(model_path):
        print(f"[GestureControl] Model not found. Downloading MediaPipe Hand Landmarker model to {model_path}...")
        url = "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task"
        try:
            os.makedirs(os.path.dirname(os.path.abspath(model_path)), exist_ok=True)
            urllib.request.urlretrieve(url, model_path)
            print("[GestureControl] Model downloaded successfully.")
        except Exception as e:
            print(f"[GestureControl] Failed to download model: {e}")
            raise


class _Smoother:
    """Exponential moving average for cursor position."""
    def __init__(self, alpha=0.35):
        self.alpha = alpha
        self.x = None; self.y = None

    def update(self, x, y):
        if self.x is None:
            self.x, self.y = x, y
        else:
            self.x = self.alpha * x + (1 - self.alpha) * self.x
            self.y = self.alpha * y + (1 - self.alpha) * self.y
        return int(self.x), int(self.y)


class _Classifier:
    def classify(self, lm) -> str:
        idx_up  = _up(lm, INDEX_TIP,  INDEX_MCP)
        mid_up  = _up(lm, MIDDLE_TIP, MIDDLE_MCP)
        rng_up  = _up(lm, RING_TIP,   RING_MCP)
        pnk_up  = _up(lm, PINKY_TIP,  PINKY_MCP)

        pinch   = _dist(lm[THUMB_TIP], lm[INDEX_TIP]) < 0.045

        # Check pinch first: if pinched, it's click or drag/hold
        if pinch:
            return "pinch"

        # Index, Middle, Ring, Pinky all up -> 4 fingers up / open palm
        if idx_up and mid_up and rng_up and pnk_up:
            return "four_up"

        # Index, Middle, Ring up, Pinky down -> 3 fingers up
        if idx_up and mid_up and rng_up and not pnk_up:
            return "three_up"

        # Index, Middle up, Ring & Pinky down -> 2 fingers up
        if idx_up and mid_up and not rng_up and not pnk_up:
            return "two_up"

        # Index up, others down -> 1 finger up
        if idx_up and not mid_up and not rng_up and not pnk_up:
            return "point"

        return "unknown"


class GestureController:
    def __init__(self, cam: int = 0, preview: bool = True):
        self.cam      = cam
        self.preview  = preview
        self.running  = False
        self._clf     = _Classifier()
        self._smooth  = _Smoother()
        self._cooldown= 0
        self._scroll_tick = 0
        self.mouse_down = False

    def _map(self, lm):
        """Map index fingertip to screen coords, with margin crop for easier edge reach."""
        tip = lm[INDEX_TIP]
        margin = 0.10
        nx = (tip.x - margin) / (1 - 2 * margin)
        ny = (tip.y - margin) / (1 - 2 * margin)
        nx = max(0.0, min(1.0, nx))
        ny = max(0.0, min(1.0, ny))
        sx = int(nx * SCREEN_W)
        sy = int(ny * SCREEN_H)
        return sx, sy

    def start(self):
        import mediapipe as mp
        from mediapipe.tasks import python
        from mediapipe.tasks.python import vision

        dir_path = os.path.dirname(os.path.abspath(__file__))
        model_path = os.path.join(dir_path, "hand_landmarker.task")

        try:
            _download_model_if_needed(model_path)
        except Exception as e:
            print(f"[GestureControl] Cannot start without model file: {e}")
            self.running = False
            return

        cap = cv2.VideoCapture(self.cam)
        if not cap.isOpened():
            print(f"[GestureControl] ERROR: Cannot open camera {self.cam}")
            self.running = False
            return

        cap.set(cv2.CAP_PROP_FRAME_WIDTH,  640)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        cap.set(cv2.CAP_PROP_FPS,          30)

        self.running = True
        print("[GestureControl] Running. Show open palm with both hands to stop.")
        print("  ☝  1 Finger   → Move cursor")
        print("  🤏 Pinch      → Click and hold (drag)")
        print("  ✌  2 Fingers  → Scroll up")
        print("  🤟 3 Fingers  → Scroll down")
        print("  🖐  4 Fingers  → Go back")
        print("  🖐🖐 Both Palms → STOP")

        base_options = python.BaseOptions(model_asset_path=model_path)
        options = vision.HandLandmarkerOptions(
            base_options=base_options,
            running_mode=vision.RunningMode.IMAGE,
            num_hands=2,
            min_hand_detection_confidence=0.75,
            min_hand_presence_confidence=0.65,
            min_tracking_confidence=0.65
        )

        HAND_CONNECTIONS = [
            (0, 1), (1, 2), (2, 3), (3, 4),
            (0, 5), (5, 6), (6, 7), (7, 8),
            (9, 10), (10, 11), (11, 12),
            (13, 14), (14, 15), (15, 16),
            (0, 17), (17, 18), (18, 19), (19, 20),
            (5, 9), (9, 13), (13, 17)
        ]

        with vision.HandLandmarker.create_from_options(options) as landmarker:
            while self.running:
                ok, frame = cap.read()
                if not ok:
                    print("[GestureControl] Camera read failed.")
                    break

                frame = cv2.flip(frame, 1)
                rgb   = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)

                try:
                    res = landmarker.detect(mp_image)
                except Exception as e:
                    print(f"[GestureControl] Landmarker detection error: {e}")
                    continue

                label = "none"

                if res.hand_landmarks:
                    # 1. Check if both palms are open (stop gesture)
                    if len(res.hand_landmarks) == 2:
                        g0 = self._clf.classify(res.hand_landmarks[0])
                        g1 = self._clf.classify(res.hand_landmarks[1])
                        if g0 == "four_up" and g1 == "four_up":
                            print("[GestureControl] Both palms open → Stop gesture control.")
                            if self.mouse_down:
                                pyautogui.mouseUp(_pause=False)
                                self.mouse_down = False
                            self.running = False
                            break

                    # 2. Process first hand gestures
                    lm = res.hand_landmarks[0]

                    if self.preview:
                        h, w, _ = frame.shape
                        for start_idx, end_idx in HAND_CONNECTIONS:
                            try:
                                start = lm[start_idx]
                                end = lm[end_idx]
                                pt1 = (int(start.x * w), int(start.y * h))
                                pt2 = (int(end.x * w), int(end.y * h))
                                cv2.line(frame, pt1, pt2, (0, 255, 0), 2)
                            except IndexError:
                                pass

                        for l in lm:
                            pt = (int(l.x * w), int(l.y * h))
                            cv2.circle(frame, pt, 5, (0, 0, 255), -1)

                    g = self._clf.classify(lm)
                    label = g

                    # If not pinching but mouse is down, release it
                    if g != "pinch" and self.mouse_down:
                        pyautogui.mouseUp(_pause=False)
                        self.mouse_down = False

                    if g == "four_up":
                        if self._cooldown == 0:
                            print("[GestureControl] Four fingers up → Go Back.")
                            pyautogui.hotkey("alt", "left", _pause=False)
                            self._cooldown = 30

                    elif g == "point":
                        sx, sy = self._map(lm)
                        sx, sy = self._smooth.update(sx, sy)
                        pyautogui.moveTo(sx, sy, duration=0, _pause=False)

                    elif g == "pinch":
                        if not self.mouse_down:
                            pyautogui.mouseDown(_pause=False)
                            self.mouse_down = True
                        sx, sy = self._map(lm)
                        sx, sy = self._smooth.update(sx, sy)
                        pyautogui.moveTo(sx, sy, duration=0, _pause=False)

                    elif g == "two_up":
                        self._scroll_tick += 1
                        if self._scroll_tick % 4 == 0:
                            pyautogui.scroll(3, _pause=False)

                    elif g == "three_up":
                        self._scroll_tick += 1
                        if self._scroll_tick % 4 == 0:
                            pyautogui.scroll(-3, _pause=False)

                else:
                    # No hands detected: release click
                    if self.mouse_down:
                        pyautogui.mouseUp(_pause=False)
                        self.mouse_down = False

                if self._cooldown > 0:
                    self._cooldown -= 1

                if self.preview:
                    cv2.putText(frame, f"Gesture: {label}", (10, 30),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 220, 0), 2)
                    cv2.putText(frame, "Press Q to quit", (10, 60),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.55, (180, 180, 180), 1)
                    cv2.imshow("Gesture Control", frame)
                    if cv2.waitKey(1) & 0xFF == ord("q"):
                        self.running = False

        cap.release()
        cv2.destroyAllWindows()
        print("[GestureControl] Stopped.")

    def stop(self):
        self.running = False


# ── process-safe public API ───────────────────────────────────────────────────
_process = None


def start_gesture_control(camera_index: int = 0, show_preview: bool = True):
    global _process
    if _process and _process.poll() is None:
        return {"status": "error", "message": "Gesture control is already running"}
    
    dir_path = os.path.dirname(os.path.abspath(__file__))
    script_path = os.path.join(dir_path, "gesture_control.py")
    
    cmd = [sys.executable, script_path, "start", str(camera_index), "true" if show_preview else "false"]
    try:
        _process = subprocess.Popen(cmd, creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0)
        return {"status": "ok", "message": "Gesture control started (background process)"}
    except Exception as e:
        return {"status": "error", "message": f"Failed to start process: {str(e)}"}


def stop_gesture_control():
    global _process
    if _process and _process.poll() is None:
        _process.terminate()
        try:
            _process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            _process.kill()
        return {"status": "ok", "message": "Gesture control stopped"}
    return {"status": "error", "message": "Gesture control was not running"}


def gesture_status():
    global _process
    if _process and _process.poll() is None:
        return {"status": "ok", "running": True,  "message": "Active"}
    return     {"status": "ok", "running": False, "message": "Not running"}


# ── CLI ───────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    action  = sys.argv[1] if len(sys.argv) > 1 else "start"
    cam     = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    preview = sys.argv[3].lower() == "true" if len(sys.argv) > 3 else True

    if action == "start":
        GestureController(cam=cam, preview=preview).start()

    elif action == "test":
        found = []
        for i in range(5):
            c = cv2.VideoCapture(i)
            if c.read()[0]:
                found.append(i)
            c.release()
        print(json.dumps({"status": "ok", "available_cameras": found}))

    else:
        print(json.dumps({"error": f"Unknown: {action}"}))
