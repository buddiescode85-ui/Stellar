"""
system_info.py - System Info: OS, CPU, RAM, and Disk specifications.
"""

import platform
import psutil

def get_cpu_info():
    brand = platform.processor() or "Unknown"
    freq = psutil.cpu_freq()
    return {
        "brand": brand,
        "cores_physical": psutil.cpu_count(logical=False),
        "cores_logical": psutil.cpu_count(logical=True),
        "usage_percent": psutil.cpu_percent(interval=0.1),
        "freq_mhz": round(freq.current, 1) if freq else None,
    }

def get_ram_info():
    vm = psutil.virtual_memory()
    return {
        "total_gb": round(vm.total / 1e9, 2),
        "used_gb": round(vm.used / 1e9, 2),
        "free_gb": round(vm.available / 1e9, 2),
        "percent_used": vm.percent,
    }

def get_disk_info():
    disks = []
    for part in psutil.disk_partitions(all=False):
        try:
            u = psutil.disk_usage(part.mountpoint)
            disks.append({
                "device": part.device,
                "mount": part.mountpoint,
                "total_gb": round(u.total / 1e9, 2),
                "used_gb": round(u.used / 1e9, 2),
                "free_gb": round(u.free / 1e9, 2),
                "percent": u.percent,
            })
        except (PermissionError, OSError):
            pass
    return disks

def get_os_info():
    u = platform.uname()
    return {
        "system": u.system,
        "hostname": u.node,
        "release": u.release,
        "machine": u.machine,
        "python": platform.python_version(),
    }

def get_system_specs():
    try:
        return {
            "status": "ok",
            "os": get_os_info(),
            "cpu": get_cpu_info(),
            "ram": get_ram_info(),
            "disks": get_disk_info(),
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}
