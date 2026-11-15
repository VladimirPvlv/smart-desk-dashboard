"""Standalone HTTP media remote & PC telemetry server for the Windows laptop.

Listens on ``http://0.0.0.0:8080`` for requests from the Raspberry Pi dashboard:
  * ``GET|POST /playpause`` — Opens https://music.youtube.com if no YouTube Music
    window is open when starting playback, then triggers the Media Play/Pause key.
  * ``GET|POST /next``      — Triggers the Media Next Track key.
  * ``GET      /telemetry`` — Returns JSON ``{"cpu_temp": 75, "gpu_temp": 70}``
    (reads GPU via ``pynvml`` or ``nvidia-smi``, and CPU via ``psutil`` / ``wmi``).
  * ``GET      /status``    — Returns JSON with current ``is_playing`` state and window status.

Run on Windows:
    pip install pyautogui psutil wmi nvidia-ml-py
    pythonw laptop_music_server.pyw
"""

from __future__ import annotations

import ctypes
import json
import logging
import os
import subprocess
import threading
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [laptop-server] %(levelname)s %(message)s",
)
log = logging.getLogger("laptop_music_server")

HOST = os.environ.get("MUSIC_SERVER_HOST", "0.0.0.0")
PORT = int(os.environ.get("MUSIC_SERVER_PORT", "8080"))
YTMUSIC_URL = "https://music.youtube.com"
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000 if os.name == "nt" else 0)

# Optional third-party key simulation libraries (falls back to native Win32 keybd_event).
try:
    import pyautogui  # type: ignore[import-not-found]
except ImportError:
    pyautogui = None

try:
    import keyboard  # type: ignore[import-not-found]
except ImportError:
    keyboard = None

# Optional telemetry libraries.
try:
    import pynvml  # type: ignore[import-not-found]

    pynvml.nvmlInit()
    _NVML_AVAILABLE = True
except Exception:
    pynvml = None
    _NVML_AVAILABLE = False

try:
    import psutil  # type: ignore[import-not-found]
except ImportError:
    psutil = None

try:
    import pythoncom  # type: ignore[import-not-found]
    import wmi  # type: ignore[import-not-found]
except ImportError:
    pythoncom = None
    wmi = None

# Win32 virtual-key codes for hardware media keys.
VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PLAY_PAUSE = 0xB3
KEYEVENTF_KEYUP = 0x0002

_STATE = {"is_playing": False}
_TLS = threading.local()


def _valid_celsius(value: float | int | None) -> int | None:
    if value is None:
        return None
    rounded = int(round(float(value)))
    if 1 <= rounded <= 125:
        return rounded
    return None


def get_gpu_temp() -> int | str:
    """Read NVIDIA GPU temperature (°C) via pynvml or nvidia-smi, returning 'N/A' on failure."""
    # 1. Fast in-process NVML query
    if _NVML_AVAILABLE and pynvml is not None:
        try:
            handle = pynvml.nvmlDeviceGetHandleByIndex(0)
            temp = pynvml.nvmlDeviceGetTemperature(handle, pynvml.NVML_TEMPERATURE_GPU)
            valid = _valid_celsius(temp)
            if valid is not None:
                return valid
        except Exception:
            pass

    # 2. Fallback to built-in nvidia-smi CLI
    try:
        proc = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=temperature.gpu",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=2.0,
            creationflags=CREATE_NO_WINDOW,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            first_line = proc.stdout.strip().splitlines()[0].strip()
            valid = _valid_celsius(float(first_line))
            if valid is not None:
                return valid
    except Exception:
        pass

    return "N/A"


def get_cpu_temp() -> int | str:
    """Read CPU temperature (°C) via psutil or WMI thermal zones, returning 'N/A' on failure."""
    # 1. Try psutil sensors_temperatures if supported on the platform
    if psutil is not None and hasattr(psutil, "sensors_temperatures"):
        try:
            sensors = psutil.sensors_temperatures() or {}
            for entries in sensors.values():
                for entry in entries:
                    valid = _valid_celsius(getattr(entry, "current", None))
                    if valid is not None:
                        return valid
        except Exception:
            pass

    # 2. Try WMI on Windows (LibreHardwareMonitor / OpenHardwareMonitor / ACPI / PerfCounters)
    if wmi is not None:
        try:
            if pythoncom is not None and not getattr(_TLS, "com_initialized", False):
                pythoncom.CoInitialize()
                _TLS.com_initialized = True

            # 2a. LibreHardwareMonitor / OpenHardwareMonitor WMI providers (if running)
            for namespace in ("root\\LibreHardwareMonitor", "root\\OpenHardwareMonitor"):
                try:
                    hw = wmi.WMI(namespace=namespace)
                    temps = [
                        float(s.Value)
                        for s in hw.Sensor()
                        if getattr(s, "SensorType", "") == "Temperature"
                        and "cpu" in str(getattr(s, "Name", "")).lower()
                        and getattr(s, "Value", None) is not None
                    ]
                    if temps:
                        valid = _valid_celsius(max(temps))
                        if valid is not None:
                            return valid
                except Exception:
                    pass

            # 2b. Standard Windows Performance Counter Thermal Zone (works without Admin)
            try:
                cim = getattr(_TLS, "cim_wmi", None)
                if cim is None:
                    cim = wmi.WMI(namespace="root\\cimv2")
                    _TLS.cim_wmi = cim
                zones = cim.Win32_PerfFormattedData_Counters_ThermalZoneInformation()
                kelvin_candidates: list[float] = []
                for zone in zones:
                    hp = getattr(zone, "HighPrecisionTemperature", None)
                    if hp and int(hp) > 2730:
                        kelvin_candidates.append(int(hp) / 10.0 - 273.15)
                    else:
                        kelvin = getattr(zone, "Temperature", None)
                        if kelvin and int(kelvin) > 273:
                            kelvin_candidates.append(float(kelvin) - 273.15)
                if kelvin_candidates:
                    valid = _valid_celsius(max(kelvin_candidates))
                    if valid is not None:
                        return valid
            except Exception:
                _TLS.cim_wmi = None

            # 2c. MSAcpi_ThermalZoneTemperature (when running elevated)
            try:
                acpi = wmi.WMI(namespace="root\\wmi")
                zones = acpi.MSAcpi_ThermalZoneTemperature()
                temps = [
                    (int(z.CurrentTemperature) / 10.0) - 273.15
                    for z in zones
                    if getattr(z, "CurrentTemperature", None)
                ]
                if temps:
                    valid = _valid_celsius(max(temps))
                    if valid is not None:
                        return valid
            except Exception:
                pass
        except Exception:
            pass

    # 3. Fallback to PowerShell CIM query if pywin32/wmi is not installed
    if os.name == "nt":
        try:
            proc = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-NonInteractive",
                    "-Command",
                    "(Get-CimInstance -Namespace root/cimv2 "
                    "-ClassName Win32_PerfFormattedData_Counters_ThermalZoneInformation "
                    "| Select-Object -ExpandProperty HighPrecisionTemperature)",
                ],
                capture_output=True,
                text=True,
                timeout=2.0,
                creationflags=CREATE_NO_WINDOW,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                readings = [
                    int(line.strip()) / 10.0 - 273.15
                    for line in proc.stdout.splitlines()
                    if line.strip().isdigit() and int(line.strip()) > 2730
                ]
                if readings:
                    valid = _valid_celsius(max(readings))
                    if valid is not None:
                        return valid
        except Exception:
            pass

    return "N/A"


def is_ytmusic_window_open() -> bool:
    """Check open Windows top-level window titles for YouTube Music."""
    if os.name != "nt":
        return True

    user32 = ctypes.windll.user32
    found = False

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def _enum_proc(hwnd: int, _lparam: int) -> bool:
        nonlocal found
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.lower()
        if "youtube music" in title or "music.youtube.com" in title:
            found = True
            return False  # stop enumerating
        return True

    user32.EnumWindows(_enum_proc, 0)
    return found


def send_media_key(action: str) -> str:
    """Press ``playpause`` or ``nexttrack`` via pyautogui, keyboard, or Win32 API."""
    if pyautogui is not None:
        key_name = "playpause" if action == "playpause" else "nexttrack"
        pyautogui.press(key_name)
        return f"pyautogui({key_name})"

    if keyboard is not None:
        key_name = "play/pause media" if action == "playpause" else "next track"
        keyboard.send(key_name)
        return f"keyboard({key_name})"

    if os.name == "nt":
        vk = VK_MEDIA_PLAY_PAUSE if action == "playpause" else VK_MEDIA_NEXT_TRACK
        ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
        ctypes.windll.user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
        return f"win32_vk(0x{vk:02X})"

    raise RuntimeError("Install pyautogui or keyboard to send media keys on this OS")


class MusicRemoteHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        self._dispatch()

    def do_POST(self) -> None:  # noqa: N802
        self._dispatch()

    def _dispatch(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        route = parsed.path.rstrip("/") or "/"
        query = urllib.parse.parse_qs(parsed.query)

        if route == "/telemetry":
            payload = {
                "cpu_temp": get_cpu_temp(),
                "gpu_temp": get_gpu_temp(),
            }
            self._send_json(200, payload)
            return

        if route == "/playpause":
            was_playing = _STATE["is_playing"]
            if "playing" in query:
                was_playing = query["playing"][0] == "1"

            opened_browser = False
            if not was_playing and not is_ytmusic_window_open():
                log.info("No YouTube Music window detected — opening %s", YTMUSIC_URL)
                webbrowser.open(YTMUSIC_URL)
                opened_browser = True
                time.sleep(2.5)  # brief delay so the tab registers before sending play

            backend_used = send_media_key("playpause")
            _STATE["is_playing"] = not was_playing
            log.info(
                " handled /playpause -> is_playing=%s (via %s, opened_browser=%s)",
                _STATE["is_playing"],
                backend_used,
                opened_browser,
            )
            self._send_json(
                200,
                {
                    "ok": True,
                    "action": "playpause",
                    "is_playing": _STATE["is_playing"],
                    "opened_browser": opened_browser,
                    "driver": backend_used,
                },
            )
            return

        if route == "/next":
            backend_used = send_media_key("nexttrack")
            _STATE["is_playing"] = True
            log.info(" handled /next (via %s)", backend_used)
            self._send_json(
                200,
                {
                    "ok": True,
                    "action": "next",
                    "is_playing": True,
                    "driver": backend_used,
                },
            )
            return

        if route in ("/", "/status"):
            self._send_json(
                200,
                {
                    "ok": True,
                    "is_playing": _STATE["is_playing"],
                    "ytmusic_window_open": is_ytmusic_window_open(),
                },
            )
            return

        self._send_json(404, {"ok": False, "error": f"Unknown endpoint: {route}"})

    def _send_json(self, status_code: int, payload: dict) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, fmt: str, *args: object) -> None:
        # Keep periodic /status and /telemetry polls quiet; action routes log explicitly.
        if not self.path.startswith(("/status", "/telemetry")):
            log.info("%s - %s", self.address_string(), fmt % args)


def main() -> None:
    server = ThreadingHTTPServer((HOST, PORT), MusicRemoteHandler)
    log.info("Laptop Music & Telemetry Server listening on http://%s:%d", HOST, PORT)
    log.info("Endpoints: POST /playpause, POST /next, GET /telemetry, GET /status")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        log.info("Shutting down server...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
