"""
brightness_control.py - Screen Brightness Control
Uses screen-brightness-control (cross-platform).
On Linux without a GUI, falls back to writing to /sys/class/backlight.
"""

import platform
import subprocess
import os

OS = platform.system()


def _get_raw() -> int:
    """Read brightness 0-100. Tries sbc first, then platform fallbacks."""
    # Try screen-brightness-control
    try:
        import screen_brightness_control as sbc
        val = sbc.get_brightness()
        if isinstance(val, list):
            if len(val) > 0:
                v = val[0]
            else:
                raise RuntimeError("No active monitors found by screen-brightness-control")
        else:
            v = val
        return int(v)
    except Exception:
        pass

    # Linux sysfs fallback
    if OS == "Linux":
        return _linux_sysfs_get()

    raise RuntimeError("Cannot read brightness. Install screen-brightness-control.")


def _set_raw(level: int) -> int:
    level = max(0, min(100, level))
    try:
        import screen_brightness_control as sbc
        sbc.set_brightness(level)
        return level
    except Exception:
        pass

    if OS == "Linux":
        return _linux_sysfs_set(level)

    raise RuntimeError("Cannot set brightness. Install screen-brightness-control.")


# ── Linux sysfs fallback ──────────────────────────────────────────────────────
def _linux_backlight_path():
    base = "/sys/class/backlight"
    if not os.path.exists(base):
        return None
    entries = os.listdir(base)
    return os.path.join(base, entries[0]) if entries else None


def _linux_sysfs_get() -> int:
    p = _linux_backlight_path()
    if not p:
        return 50
    try:
        cur = int(open(f"{p}/brightness").read().strip())
        mx  = int(open(f"{p}/max_brightness").read().strip())
        return int(cur / mx * 100)
    except Exception:
        return 50


def _linux_sysfs_set(level: int) -> int:
    p = _linux_backlight_path()
    if not p:
        raise RuntimeError("No backlight device found in /sys/class/backlight")
    mx  = int(open(f"{p}/max_brightness").read().strip())
    val = int(level / 100 * mx)
    # needs root or udev rule
    try:
        with open(f"{p}/brightness", "w") as f:
            f.write(str(val))
    except PermissionError:
        subprocess.run(["sudo", "tee", f"{p}/brightness"],
                       input=str(val), text=True, capture_output=True)
    return level


# ── Public API ────────────────────────────────────────────────────────────────

def get_brightness():
    try:
        return {"status": "ok", "brightness": _get_raw()}
    except Exception as e:
        return {"status": "error", "message": str(e)}

def set_brightness(level: int):
    try:
        v = _set_raw(int(level))
        return {"status": "ok", "brightness": v, "message": f"Brightness set to {v}%"}
    except Exception as e:
        return {"status": "error", "message": str(e)}

def increase_brightness(amount: int = 10):
    try:
        v = _set_raw(_get_raw() + int(amount))
        return {"status": "ok", "brightness": v, "message": f"Brightness → {v}%"}
    except Exception as e:
        return {"status": "error", "message": str(e)}

def decrease_brightness(amount: int = 10):
    try:
        v = _set_raw(_get_raw() - int(amount))
        return {"status": "ok", "brightness": v, "message": f"Brightness → {v}%"}
    except Exception as e:
        return {"status": "error", "message": str(e)}
