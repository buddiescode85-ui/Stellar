"""
wifi_bluetooth.py - WiFi & Bluetooth Toggle
Windows / macOS / Linux
"""

import platform
import subprocess

OS = platform.system()


def _run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


# ══════════════════════════════════════════════════════════════════════════════
# WIFI
# ══════════════════════════════════════════════════════════════════════════════

def _get_wifi_interface_name_windows() -> str:
    r = _run(["netsh", "interface", "show", "interface"])
    for line in r.stdout.splitlines():
        if "Wi-Fi" in line or "WiFi" in line or "Wireless" in line:
            import re
            parts = re.split(r'\s{2,}', line.strip())
            if len(parts) >= 4:
                return parts[-1]
    return "Wi-Fi"

def _wifi_on_windows() -> bool:
    iface = _get_wifi_interface_name_windows()
    r = _run(["powershell", "-NoProfile", "-Command", f"(Get-NetAdapter -Name '{iface}').Status"])
    if r.returncode == 0 and r.stdout.strip():
        return "Up" in r.stdout
    # Fallback to netsh
    r = _run(["netsh", "interface", "show", "interface"])
    for line in r.stdout.splitlines():
        if iface in line:
            return "Enabled" in line or "Connected" in line
    return False

def _wifi_set_windows(on: bool):
    action = "enable" if on else "disable"
    iface = _get_wifi_interface_name_windows()
    r = _run(["netsh", "interface", "set", "interface", iface, action])
    if r.returncode != 0:
        if "elevation" in r.stderr.lower() or "administrator" in r.stderr.lower() or "privilege" in r.stderr.lower():
            raise PermissionError("This operation requires elevation. Please run CMD/terminal as Administrator.")
        raise RuntimeError(r.stderr.strip() or f"Failed to set WiFi state: {r.returncode}")

def _wifi_on_mac()  -> bool:
    r = _run(["networksetup", "-getairportpower", "en0"])
    return "On" in r.stdout

def _wifi_set_mac(on: bool):
    _run(["networksetup", "-setairportpower", "en0", "on" if on else "off"])

def _wifi_on_linux() -> bool:
    r = _run(["nmcli", "radio", "wifi"])
    return "enabled" in r.stdout.lower()

def _wifi_set_linux(on: bool):
    _run(["nmcli", "radio", "wifi", "on" if on else "off"])


def get_wifi_status():
    try:
        if OS == "Windows":  on = _wifi_on_windows()
        elif OS == "Darwin": on = _wifi_on_mac()
        else:                on = _wifi_on_linux()
        return {"status": "ok", "wifi": "on" if on else "off", "enabled": on}
    except Exception as e:
        return {"status": "error", "message": str(e)}

def enable_wifi():
    try:
        if OS == "Windows":  _wifi_set_windows(True)
        elif OS == "Darwin": _wifi_set_mac(True)
        else:                _wifi_set_linux(True)
        return {"status": "ok", "message": "WiFi turned ON"}
    except Exception as e:
        return {"status": "error", "message": str(e)}

def disable_wifi():
    try:
        if OS == "Windows":  _wifi_set_windows(False)
        elif OS == "Darwin": _wifi_set_mac(False)
        else:                _wifi_set_linux(False)
        return {"status": "ok", "message": "WiFi turned OFF"}
    except Exception as e:
        return {"status": "error", "message": str(e)}

def toggle_wifi():
    s = get_wifi_status()
    if s.get("status") == "error": return s
    return disable_wifi() if s["enabled"] else enable_wifi()


# ══════════════════════════════════════════════════════════════════════════════
# BLUETOOTH
# ══════════════════════════════════════════════════════════════════════════════

def _bt_on_windows() -> bool:
    script = (
        "Get-PnpDevice -Class Bluetooth -ErrorAction SilentlyContinue | "
        "Where-Object { $_.InstanceId -like 'USB*' -or $_.InstanceId -like 'PCI*' -or $_.InstanceId -like 'ACPI*' -or "
        "$_.FriendlyName -like '*Bluetooth*Adapter*' -or $_.FriendlyName -like '*Wireless Bluetooth*' } | "
        "Select-Object -ExpandProperty Status"
    )
    r = _run(["powershell", "-NoProfile", "-Command", script])
    if r.returncode == 0 and r.stdout.strip():
        return "OK" in r.stdout
    return False

def _bt_set_windows(on: bool):
    action = "Enable-PnpDevice" if on else "Disable-PnpDevice"
    script = (
        f"{action} -InstanceId (Get-PnpDevice -Class Bluetooth -ErrorAction SilentlyContinue | "
        "Where-Object { $_.InstanceId -like 'USB*' -or $_.InstanceId -like 'PCI*' -or $_.InstanceId -like 'ACPI*' -or "
        "$_.FriendlyName -like '*Bluetooth*Adapter*' -or $_.FriendlyName -like '*Wireless Bluetooth*' } | "
        "Select-Object -ExpandProperty InstanceId) -Confirm:$false"
    )
    r = _run(["powershell", "-NoProfile", "-Command", script])
    if r.returncode != 0:
        if "privilege" in r.stderr.lower() or "generic failure" in r.stderr.lower() or "elevation" in r.stderr.lower():
            raise PermissionError("This operation requires elevation. Please run CMD/terminal as Administrator.")
        raise RuntimeError(r.stderr.strip() or f"Failed to set Bluetooth state: {r.returncode}")

def _bt_on_mac() -> bool:
    r = _run(["blueutil", "--power"])
    return r.stdout.strip() == "1"

def _bt_set_mac(on: bool):
    _run(["blueutil", "--power", "1" if on else "0"])

def _bt_on_linux() -> bool:
    r = _run(["bluetoothctl", "show"])
    return "Powered: yes" in r.stdout

def _bt_set_linux(on: bool):
    cmd = "power on" if on else "power off"
    subprocess.run(["bluetoothctl", "--", cmd], capture_output=True)


def get_bluetooth_status():
    try:
        if OS == "Windows":  on = _bt_on_windows()
        elif OS == "Darwin": on = _bt_on_mac()
        else:                on = _bt_on_linux()
        return {"status": "ok", "bluetooth": "on" if on else "off", "enabled": on}
    except Exception as e:
        return {"status": "error", "message": str(e)}

def enable_bluetooth():
    try:
        if OS == "Windows":  _bt_set_windows(True)
        elif OS == "Darwin": _bt_set_mac(True)
        else:                _bt_set_linux(True)
        return {"status": "ok", "message": "Bluetooth turned ON"}
    except Exception as e:
        return {"status": "error", "message": str(e)}

def disable_bluetooth():
    try:
        if OS == "Windows":  _bt_set_windows(False)
        elif OS == "Darwin": _bt_set_mac(False)
        else:                _bt_set_linux(False)
        return {"status": "ok", "message": "Bluetooth turned OFF"}
    except Exception as e:
        return {"status": "error", "message": str(e)}

def toggle_bluetooth():
    s = get_bluetooth_status()
    if s.get("status") == "error": return s
    return disable_bluetooth() if s["enabled"] else enable_bluetooth()
