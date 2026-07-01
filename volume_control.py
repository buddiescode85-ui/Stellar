"""
volume_control.py - System Volume Control
Works on Windows (pycaw), macOS (osascript), Linux (pactl/amixer).
"""

import platform
import subprocess

OS = platform.system()


# ── Windows ───────────────────────────────────────────────────────────────────
class _WindowsVolume:
    def __init__(self):
        from ctypes import cast, POINTER
        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
        devices = AudioUtilities.GetSpeakers()
        if hasattr(devices, "EndpointVolume"):
            self.vol = devices.EndpointVolume
        else:
            interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            self.vol = cast(interface, POINTER(IAudioEndpointVolume))

    def get(self):        return int(self.vol.GetMasterVolumeLevelScalar() * 100)
    def set(self, n):     n = max(0, min(100, n)); self.vol.SetMasterVolumeLevelScalar(n/100, None); return n
    def mute(self):       self.vol.SetMute(1, None)
    def unmute(self):     self.vol.SetMute(0, None)
    def is_muted(self):   return bool(self.vol.GetMute())


# ── macOS ─────────────────────────────────────────────────────────────────────
class _MacVolume:
    def _run(self, script):
        return subprocess.run(["osascript", "-e", script], capture_output=True, text=True)

    def get(self):
        r = self._run("output volume of (get volume settings)")
        return int(r.stdout.strip()) if r.stdout.strip().isdigit() else 50

    def set(self, n):
        n = max(0, min(100, n))
        self._run(f"set volume output volume {n}")
        return n

    def mute(self):       self._run("set volume with output muted")
    def unmute(self):     self._run("set volume without output muted")

    def is_muted(self):
        r = self._run("output muted of (get volume settings)")
        return r.stdout.strip() == "true"


# ── Linux ─────────────────────────────────────────────────────────────────────
class _LinuxVolume:
    # Try pactl first (PulseAudio/PipeWire), fall back to amixer
    def _has_pactl(self):
        return subprocess.run(["which", "pactl"], capture_output=True).returncode == 0

    def _sh(self, cmd):
        return subprocess.run(cmd, shell=True, capture_output=True, text=True)

    def get(self):
        if self._has_pactl():
            r = self._sh("pactl get-sink-volume @DEFAULT_SINK@ | grep -oP '\\d+(?=%)' | head -1")
        else:
            r = self._sh("amixer get Master | grep -oP '\\d+(?=%)' | head -1")
        try:    return int(r.stdout.strip())
        except: return 50

    def set(self, n):
        n = max(0, min(100, n))
        if self._has_pactl():
            self._sh(f"pactl set-sink-volume @DEFAULT_SINK@ {n}%")
        else:
            self._sh(f"amixer set Master {n}%")
        return n

    def mute(self):
        if self._has_pactl():  self._sh("pactl set-sink-mute @DEFAULT_SINK@ 1")
        else:                  self._sh("amixer set Master mute")

    def unmute(self):
        if self._has_pactl():  self._sh("pactl set-sink-mute @DEFAULT_SINK@ 0")
        else:                  self._sh("amixer set Master unmute")

    def is_muted(self):
        if self._has_pactl():
            r = self._sh("pactl get-sink-mute @DEFAULT_SINK@")
            return "yes" in r.stdout.lower()
        else:
            r = self._sh("amixer get Master | grep -o '\\[off\\]'")
            return bool(r.stdout.strip())


def _ctrl():
    if OS == "Windows": return _WindowsVolume()
    if OS == "Darwin":  return _MacVolume()
    return _LinuxVolume()


# ── Public API ────────────────────────────────────────────────────────────────

def get_volume():
    try:
        c = _ctrl()
        return {"status": "ok", "volume": c.get(), "muted": c.is_muted()}
    except Exception as e:
        return {"status": "error", "message": str(e)}

def set_volume(level: int):
    try:
        c = _ctrl(); v = c.set(int(level))
        return {"status": "ok", "volume": v, "message": f"Volume set to {v}%"}
    except Exception as e:
        return {"status": "error", "message": str(e)}

def increase_volume(amount: int = 10):
    try:
        c = _ctrl(); v = c.set(c.get() + int(amount))
        return {"status": "ok", "volume": v, "message": f"Volume → {v}%"}
    except Exception as e:
        return {"status": "error", "message": str(e)}

def decrease_volume(amount: int = 10):
    try:
        c = _ctrl(); v = c.set(c.get() - int(amount))
        return {"status": "ok", "volume": v, "message": f"Volume → {v}%"}
    except Exception as e:
        return {"status": "error", "message": str(e)}

def mute_volume():
    try:    _ctrl().mute();   return {"status": "ok", "message": "Muted"}
    except Exception as e:    return {"status": "error", "message": str(e)}

def unmute_volume():
    try:    _ctrl().unmute(); return {"status": "ok", "message": "Unmuted"}
    except Exception as e:    return {"status": "error", "message": str(e)}

def toggle_mute():
    try:
        c = _ctrl()
        if c.is_muted(): c.unmute(); return {"status": "ok", "message": "Unmuted"}
        else:            c.mute();   return {"status": "ok", "message": "Muted"}
    except Exception as e:
        return {"status": "error", "message": str(e)}
