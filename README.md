# Smart Desk Dashboard

A touch-screen kiosk companion dashboard for the **Raspberry Pi 4B**, built with Python and **Flet 1.x**.

## Features & Modes

1. **Focus Mode**
   - **Google Calendar Agenda**: Upcoming 48-hour schedule with color-coded highlights for Technion lectures/tutorials, math tutoring, and work shifts.
   - **Google Tasks Checklist**: Touch-friendly interactive task list with instant local feedback and background sync.
   - **YouTube Music Mini-Player**: Compact album art, scrolling marquee title, and playback controls.

2. **Free Mode**
   - **Fullscreen YouTube Music Player**: High-resolution album art, track/artist details, progress bar, and playback controls synced with Focus Mode.
   - **Haifa Public Transport & Weather/News**: Modular cards ready for local transit and forecast feeds.

3. **Gaming Mode (Apex Hub)**
   - **Apex Legends Map Rotation**: Live Battle Royale map tracker with a smooth local countdown timer and background map artwork.
   - **EU Datacenter Ping Graph**: Real-time `flet-charts` latency graph monitoring Frankfurt and Belgium targets.
   - **Laptop Telemetry Card**: Placeholder for ASUS ROG Strix G712LWS UDP telemetry packets.

---

## Raspberry Pi Setup

### 1. System Packages
Install `mpv` and `yt-dlp` (used by the headless YouTube Music audio backend) plus `git` and `python3-venv`:
```bash
sudo apt update
sudo apt install -y git python3-venv python3-pip mpv yt-dlp iputils-ping
```

### 2. Clone & Install Python Dependencies
```bash
git clone https://github.com/Empty-name/smart-desk-dashboard.git
cd smart-desk-dashboard
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

### 3. Configure Credentials (`credentials/`)
Create a `credentials/` folder in the project root (ignored by Git) and add the following files as needed:

- **Google Calendar & Tasks**:
  - `credentials/credentials.json` — OAuth 2.0 **Desktop app** client secrets downloaded from Google Cloud Console (with Google Calendar API and Google Tasks API enabled).
  - `credentials/token.json` — Generated automatically after the first OAuth sign-in. (If running headless on the Pi, complete the first login on your PC and copy `token.json` to the Pi.)
- **YouTube Music**:
  - `credentials/headers_auth.json` — Browser request headers exported from an authenticated `POST` to `music.youtube.com/youtubei/v1/browse`.
- **Apex Legends Map Rotation**:
  - `credentials/apex_api_key.txt` — Plain-text API key from [mozambiquehe.re](https://portal.apexlegendsapi.com/).

### 4. Run the Dashboard
- **Native Desktop Kiosk Mode (Fullscreen)**:
  ```bash
  source venv/bin/activate
  python main.py
  ```
- **Web Browser Mode (Optional)**:
  ```bash
  source venv/bin/activate
  flet run --web --port 8550 main.py
  ```
