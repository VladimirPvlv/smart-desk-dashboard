"""Standalone HTTP media remote server to run on the Windows laptop.

Listens on ``http://0.0.0.0:8080`` for requests from the Raspberry Pi dashboard:
  * ``GET|POST /playpause`` — Opens https://music.youtube.com if no YouTube Music
    window is open when starting playback, then triggers the Media Play/Pause key.
  * ``GET|POST /next``      — Triggers the Media Next Track key.
  * ``GET      /status``    — Returns JSON with current ``is_playing`` state and window status.

Run on Windows:
    pip install pyautogui
    python laptop_music_server.py
"""

from __future__ import annotations

import ctypes
import json
import logging
import os
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

logging.basicConfig(level=logging.INFO, format="%(asctime)s [laptop-music] %(levelname)s %(message)s")
log = logging.getLogger("laptop_music_server")

HOST = os.environ.get("MUSIC_SERVER_HOST", "0.0.0.0")
PORT = int(os.environ.get("MUSIC_SERVER_PORT", "8080"))
YTMUSIC_URL = "https://music.youtube.com"

# Optional third-party key simulation libraries (falls back to native Win32 keybd_event).
try:
    import pyautogui  # type: ignore[import-not-found]
except ImportError:
    pyautogui = None

try:
    import keyboard  # type: ignore[import-not-found]
except ImportError:
    keyboard = None

# Win32 virtual-key codes for hardware media keys.
VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PLAY_PAUSE = 0xB3
KEYEVENTF_KEYUP = 0x0002

_STATE = {"is_playing": False}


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
        # Keep periodic /status polls quiet; action routes log explicitly above.
        if not self.path.startswith("/status"):
            log.info("%s - %s", self.address_string(), fmt % args)


def main() -> None:
    server = ThreadingHTTPServer((HOST, PORT), MusicRemoteHandler)
    log.info("Laptop Music Remote Server listening on http://%s:%d", HOST, PORT)
    log.info("Endpoints: POST /playpause, POST /next, GET /status")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        log.info("Shutting down server...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
