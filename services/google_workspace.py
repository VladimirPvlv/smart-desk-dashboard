"""Google Calendar + Google Tasks service.

Every blocking Google API / OAuth call runs through ``asyncio.to_thread`` so the
Flet event loop is never blocked. Results are applied to ``AppState`` back on the
event loop, followed by ``app_state.notify("workspace")``.
"""

from __future__ import annotations

import asyncio
import logging
import os
import threading
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

from state.app_state import TOPIC_WORKSPACE, AppState
from state.models import CalendarEvent, TaskItem

log = logging.getLogger(__name__)

SCOPES = [
    "https://www.googleapis.com/auth/calendar.readonly",
    "https://www.googleapis.com/auth/tasks",  # read + write (needed for toggling)
]

CREDENTIALS_DIR = Path(__file__).resolve().parent.parent / "credentials"
DEFAULT_TASKLIST = "@default"
MAX_BACKOFF_SEC = 600


class CredentialsMissingError(RuntimeError):
    """credentials.json is absent, so the first-time OAuth flow cannot run."""


class GoogleWorkspaceService:
    def __init__(
        self,
        app_state: AppState,
        credentials_dir: Path = CREDENTIALS_DIR,
        poll_interval_sec: float = 120.0,
        lookahead: timedelta = timedelta(hours=48),
    ) -> None:
        self._state = app_state
        self._credentials_file = credentials_dir / "credentials.json"
        self._token_file = credentials_dir / "token.json"
        self._poll_interval = poll_interval_sec
        self._lookahead = lookahead

        self._creds: Credentials | None = None
        self._calendar: Any = None
        self._tasks: Any = None
        # httplib2 (used by googleapiclient) is not thread-safe: serialise API calls.
        self._api_lock = threading.Lock()
        # Serialise refresh/toggle on the event loop so they cannot interleave.
        self._sync_lock = asyncio.Lock()
        # task_id -> desired completion, for toggles not yet confirmed by the API.
        self._pending_toggles: dict[str, bool] = {}

    # ------------------------------------------------------------------ #
    # Public async API
    # ------------------------------------------------------------------ #

    async def run(self) -> None:
        """Polling loop. Start with ``page.run_task(service.run)``; cancel to stop."""
        log.info("Google Workspace service started.")
        delay = self._poll_interval
        while True:
            try:
                await self.refresh()
                log.info(
                    "Google Workspace synced (%d events, %d tasks).",
                    len(self._state.workspace.events),
                    len(self._state.workspace.tasks),
                )
                delay = self._poll_interval
            except CredentialsMissingError as exc:
                self._set_status("setup_required", str(exc))
                log.warning("Google Calendar/Tasks skipped: %s", exc)
                return  # nothing to poll until the user adds credentials.json
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.exception("Google Workspace refresh failed")
                self._set_status("error", f"{type(exc).__name__}: {exc}")
                delay = min(max(delay, 15) * 2, MAX_BACKOFF_SEC)
            await asyncio.sleep(delay)

    async def refresh(self) -> None:
        """Fetch events + tasks once and publish them to AppState."""
        async with self._sync_lock:
            ws = self._state.workspace
            if ws.status != "ok":
                self._set_status("syncing", None)
            await asyncio.wait_for(self._ensure_authorized(), timeout=15.0)
            events, tasks = await asyncio.wait_for(
                asyncio.to_thread(self._fetch_all_blocking), timeout=15.0
            )
            # Keep optimistic state for toggles the API has not confirmed yet.
            for task in tasks:
                if task.id in self._pending_toggles:
                    task.is_completed = self._pending_toggles[task.id]
            ws.events = events
            ws.tasks = tasks
            ws.status = "ok"
            ws.error = None
            ws.last_synced = datetime.now().astimezone()
            self._state.notify(TOPIC_WORKSPACE)

    async def toggle_task(self, task_id: str, completed: bool) -> None:
        """Mark a task completed / pending. Updates local state first, reverts on failure."""
        self._pending_toggles[task_id] = completed
        previous = self._set_local_completed(task_id, completed)
        try:
            async with self._sync_lock:
                await self._ensure_authorized()
                await asyncio.to_thread(self._patch_task_blocking, task_id, completed)
        except asyncio.CancelledError:
            self._pending_toggles.pop(task_id, None)
            raise
        except CredentialsMissingError as exc:
            self._pending_toggles.pop(task_id, None)
            if previous is not None:
                self._set_local_completed(task_id, previous)
            self._set_status("setup_required", str(exc))
        except Exception as exc:
            log.exception("Failed to toggle task %s", task_id)
            self._pending_toggles.pop(task_id, None)
            if previous is not None:
                self._set_local_completed(task_id, previous)
            self._set_status("error", f"Could not update task: {exc}")
        else:
            self._pending_toggles.pop(task_id, None)

    # ------------------------------------------------------------------ #
    # Local state helpers (event loop only)
    # ------------------------------------------------------------------ #

    def _set_local_completed(self, task_id: str, completed: bool) -> bool | None:
        """Set a task's flag locally; returns the previous value (None if unknown)."""
        for task in self._state.workspace.tasks:
            if task.id == task_id:
                previous, task.is_completed = task.is_completed, completed
                return previous
        return None

    def _set_status(self, status: str, error: str | None) -> None:
        ws = self._state.workspace
        ws.status = status
        ws.error = error
        self._state.notify(TOPIC_WORKSPACE)

    async def _ensure_authorized(self) -> None:
        if self._creds is None:
            self._creds = await asyncio.to_thread(self._authorize_blocking)

    # ------------------------------------------------------------------ #
    # Blocking code: ONLY call through asyncio.to_thread
    # ------------------------------------------------------------------ #

    def _authorize_blocking(self) -> Credentials:
        with self._api_lock:
            creds: Credentials | None = None
            if self._token_file.exists():
                try:
                    creds = Credentials.from_authorized_user_file(str(self._token_file), SCOPES)
                except ValueError:
                    log.warning("token.json is invalid; re-authorising")

            if creds and creds.valid:
                return creds

            if creds and creds.expired and creds.refresh_token:
                try:
                    creds.refresh(Request())
                    self._save_token(creds)
                    return creds
                except RefreshError:
                    log.warning("Token refresh failed; re-authorising")

            if not self._credentials_file.exists():
                raise CredentialsMissingError(
                    f"Missing {self._credentials_file}. Download an OAuth 'Desktop app' "
                    "client from Google Cloud Console and save it there."
                )

            if os.name != "nt":
                # Avoid launching Chromium on a Raspberry Pi kiosk if token.json is missing.
                raise CredentialsMissingError(
                    "Missing credentials/token.json on Raspberry Pi. Run once on your PC "
                    "to authorise and copy credentials/token.json to the Pi."
                )

            flow = InstalledAppFlow.from_client_secrets_file(str(self._credentials_file), SCOPES)
            creds = flow.run_local_server(port=0, timeout_seconds=300)
            self._save_token(creds)
            return creds

    def _save_token(self, creds: Credentials) -> None:
        self._token_file.parent.mkdir(parents=True, exist_ok=True)
        self._token_file.write_text(creds.to_json(), encoding="utf-8")

    def _calendar_api(self) -> Any:
        if self._calendar is None:
            self._calendar = build("calendar", "v3", credentials=self._creds, cache_discovery=False)
        return self._calendar

    def _tasks_api(self) -> Any:
        if self._tasks is None:
            self._tasks = build("tasks", "v1", credentials=self._creds, cache_discovery=False)
        return self._tasks

    def _fetch_all_blocking(self) -> tuple[list[CalendarEvent], list[TaskItem]]:
        with self._api_lock:
            token_before = self._creds.token if self._creds else None
            events = self._fetch_events()
            tasks = self._fetch_tasks()
            # googleapiclient refreshes expired access tokens transparently; persist them.
            if self._creds and self._creds.token != token_before:
                self._save_token(self._creds)
            return events, tasks

    def _fetch_events(self) -> list[CalendarEvent]:
        now = datetime.now().astimezone()
        response = (
            self._calendar_api()
            .events()
            .list(
                calendarId="primary",
                timeMin=now.isoformat(),
                timeMax=(now + self._lookahead).isoformat(),
                singleEvents=True,
                orderBy="startTime",
                maxResults=50,
            )
            .execute(num_retries=2)
        )
        events: list[CalendarEvent] = []
        for item in response.get("items", []):
            if item.get("status") == "cancelled":
                continue
            start, all_day = _parse_event_time(item.get("start", {}))
            end, _ = _parse_event_time(item.get("end", {}))
            if start is None:
                continue
            events.append(
                CalendarEvent(
                    title=item.get("summary") or "(No title)",
                    start_time=start,
                    end_time=end or start,
                    all_day=all_day,
                )
            )
        return events

    def _fetch_tasks(self) -> list[TaskItem]:
        response = (
            self._tasks_api()
            .tasks()
            .list(
                tasklist=DEFAULT_TASKLIST,
                showCompleted=False,
                showHidden=False,
                maxResults=100,
            )
            .execute(num_retries=2)
        )
        return [
            TaskItem(
                id=item["id"],
                title=(item.get("title") or "").strip() or "(Untitled)",
                is_completed=item.get("status") == "completed",
            )
            for item in response.get("items", [])
            if item.get("status") != "completed"
        ]

    def _patch_task_blocking(self, task_id: str, completed: bool) -> None:
        body: dict[str, Any] = (
            {"status": "completed"} if completed else {"status": "needsAction", "completed": None}
        )
        with self._api_lock:
            self._tasks_api().tasks().patch(
                tasklist=DEFAULT_TASKLIST, task=task_id, body=body
            ).execute(num_retries=2)


def _parse_event_time(raw: dict[str, Any]) -> tuple[datetime | None, bool]:
    """Parse a Calendar API start/end dict into a local aware datetime."""
    if "dateTime" in raw:
        return datetime.fromisoformat(raw["dateTime"]).astimezone(), False
    if "date" in raw:
        day = date.fromisoformat(raw["date"])
        return datetime.combine(day, time.min).astimezone(), True
    return None, False
