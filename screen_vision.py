"""
screen_vision.py - Screen capture, OCR, mouse/keyboard control
Text-only click matching (no coordinate clicks). Supports fuzzy/similar-word matching.
"""

import os
import numpy as np
import cv2
import pyautogui
import mss
from PIL import Image
from difflib import SequenceMatcher

pyautogui.FAILSAFE = False   # don't crash if mouse hits corner

# ── tesseract / OCR ───────────────────────────────────────────────────────────
try:
    import pytesseract
    if os.name == "nt":
        _tess_paths = [
            r"C:\Program Files\Tesseract-OCR\tesseract.exe",
            r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
        ]
        for p in _tess_paths:
            if os.path.exists(p):
                pytesseract.pytesseract.tesseract_cmd = p
                break
    # Verify binary is functional
    pytesseract.get_tesseract_version()
    OCR_OK = True
except Exception:
    OCR_OK = False


# ── screen capture ────────────────────────────────────────────────────────────

def _grab(region=None) -> np.ndarray:
    """Return a BGR numpy array of the screen or a region."""
    with mss.mss() as sct:
        mon = region or sct.monitors[0]
        img = sct.grab(mon)
        frame = np.array(img)
        return cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)


def _fuzzy_match(target_word: str, ocr_word: str, threshold: float = 0.7) -> bool:
    """Check if two words match exactly, by containment, or by fuzzy similarity."""
    tw = target_word.lower()
    ow = ocr_word.lower()
    if not ow:
        return False
    # exact or containment
    if tw == ow or tw in ow or ow in tw:
        return True
    # fuzzy similarity (handles typos like "entsr" → "enter")
    return SequenceMatcher(None, tw, ow).ratio() >= threshold


def find_text_on_screen(target: str, region=None):
    """Find bounding boxes of target string (single or multi-word) on screen via OCR.
    Supports fuzzy matching so slight typos still find text."""
    if not OCR_OK:
        return {"status": "error", "message": "Tesseract not available"}
    try:
        target_clean = " ".join(target.lower().split())
        if not target_clean:
            return {"status": "error", "message": "Empty search target"}

        frame = _grab(region)
        scale = 2
        h, w  = frame.shape[:2]
        big   = cv2.resize(frame, (w*scale, h*scale), interpolation=cv2.INTER_LINEAR)
        pil   = Image.fromarray(cv2.cvtColor(big, cv2.COLOR_BGR2RGB))
        data  = pytesseract.image_to_data(pil, output_type=pytesseract.Output.DICT, config="--psm 6")

        n_words = len(data["text"])
        words = [w.strip() for w in data["text"]]
        target_words = target_clean.split()
        t_len = len(target_words)
        exact_matches = []
        fuzzy_matches = []

        for i in range(n_words - t_len + 1):
            # --- exact / containment pass ---
            exact = True
            for j in range(t_len):
                tw = target_words[j]
                ow = words[i + j].lower()
                if not (tw == ow or tw in ow or ow in tw):
                    exact = False
                    break

            # --- fuzzy pass (only if exact failed) ---
            fuzzy = False
            if not exact:
                fuzzy = True
                for j in range(t_len):
                    if not _fuzzy_match(target_words[j], words[i + j]):
                        fuzzy = False
                        break

            if exact or fuzzy:
                # Ensure they are on the same line, paragraph, and block
                same_line = True
                for j in range(1, t_len):
                    if (data["block_num"][i] != data["block_num"][i+j] or
                        data["par_num"][i] != data["par_num"][i+j] or
                        data["line_num"][i] != data["line_num"][i+j]):
                        same_line = False
                        break

                if same_line:
                    x_min = min(data["left"][i + j] for j in range(t_len))
                    y_min = min(data["top"][i + j] for j in range(t_len))
                    x_max = max(data["left"][i + j] + data["width"][i + j] for j in range(t_len))
                    y_max = max(data["top"][i + j] + data["height"][i + j] for j in range(t_len))

                    cx = (x_min + (x_max - x_min) // 2) // scale
                    cy = (y_min + (y_max - y_min) // 2) // scale

                    entry = {
                        "word": " ".join(words[i:i+t_len]),
                        "cx": cx,
                        "cy": cy
                    }
                    if exact:
                        exact_matches.append(entry)
                    else:
                        fuzzy_matches.append(entry)

        # Prefer exact matches; fall back to fuzzy
        matches = exact_matches if exact_matches else fuzzy_matches
        return {"status": "ok", "target": target, "found": len(matches) > 0, "matches": matches}
    except Exception as e:
        return {"status": "error", "message": str(e)}


# ── click / interact (text-only, no coordinate clicks) ───────────────────────

def click_text(target: str):
    """Click on text found on screen via OCR. Supports fuzzy matching."""
    r = find_text_on_screen(target)
    if r.get("status") == "error":  return r
    if not r.get("found"):
        return {"status": "error", "message": f"'{target}' not found on screen"}
    m = r["matches"][0]
    pyautogui.moveTo(m["cx"], m["cy"], duration=0.25)
    pyautogui.click()
    return {"status": "ok", "message": f"Clicked '{target}' at ({m['cx']}, {m['cy']})"}


def press_key(key: str):
    """Press a keyboard key."""
    pyautogui.press(key.lower())
    return {"status": "ok", "message": f"Pressed: {key}"}


def type_into_focused(text: str):
    """Type text into the currently focused input field."""
    try:
        import pyperclip
        pyperclip.copy(text)
        pyautogui.hotkey("ctrl", "v")
    except Exception:
        pyautogui.typewrite(text, interval=0.03)
    return {"status": "ok", "message": f"Typed: {text}"}
