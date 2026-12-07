"""System control offline: battery, volume, Wi-Fi (Windows APIs; harmless no-ops elsewhere)."""

from __future__ import annotations

import ctypes
import os
import re
import subprocess


class _SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [("ACLineStatus", ctypes.c_byte), ("BatteryFlag", ctypes.c_byte),
                ("BatteryLifePercent", ctypes.c_byte), ("SystemStatusFlag", ctypes.c_byte),
                ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]


def battery_status() -> tuple[int | None, bool]:
    """(percent or None if no battery, charging)."""
    st = _SYSTEM_POWER_STATUS()
    if os.name != "nt" or not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(st)):
        return None, False
    pct = st.BatteryLifePercent & 0xFF
    no_battery = (st.BatteryFlag & 0xFF) == 128 or pct == 255
    return (None if no_battery else pct), st.ACLineStatus == 1


VOLUME_KEYS = {"volume_up": 0xAF, "volume_down": 0xAE, "mute": 0xAD}


def send_volume_key(kind: str, presses: int = 5) -> None:
    """volume_up / volume_down (``presses`` steps) or mute (toggles)."""
    if os.name != "nt":
        return
    vk = VOLUME_KEYS[kind]
    for _ in range(1 if kind == "mute" else presses):
        ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
        ctypes.windll.user32.keybd_event(vk, 0, 2, 0)


def wifi_status() -> tuple[bool | None, str]:
    """(connected or None if unknown, SSID)."""
    try:
        out = subprocess.run(["netsh", "wlan", "show", "interfaces"], capture_output=True, text=True,
                             timeout=4, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except Exception:
        return None, ""
    state = re.search(r"^\s*State\s*:\s*(.+)$", out, re.M)
    ssid = re.search(r"^\s*SSID\s*:\s*(.+)$", out, re.M)
    if not state:
        return None, ""
    return state.group(1).strip().lower() == "connected", (ssid.group(1).strip() if ssid else "")
