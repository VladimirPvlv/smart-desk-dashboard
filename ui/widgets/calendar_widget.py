"""Compact agenda widget for 480x320 screen."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import flet as ft

from state.models import CalendarEvent

_CATEGORIES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("technion", "lecture", "tutorial", "exam", "הרצאה", "תרגול", "טכניון"), ft.Colors.BLUE_400),
    (("tutor", "math", "lesson", "שיעור", "מתמטיקה"), ft.Colors.AMBER_400),
    (("shift", "work", "משמרת", "עבודה"), ft.Colors.GREEN_400),
)
_DEFAULT_ACCENT = ft.Colors.INDIGO_300


def _accent_for(title: str) -> str:
    lowered = title.lower()
    for keywords, colour in _CATEGORIES:
        if any(k in lowered for k in keywords):
            return colour
    return _DEFAULT_ACCENT


def _day_label(day: date, today: date) -> str:
    if day == today:
        return "Today"
    if day == today + timedelta(days=1):
        return "Tomorrow"
    return day.strftime("%a %d %b")


def _time_label(event: CalendarEvent) -> str:
    if event.all_day:
        return "All day"
    return f"{event.start_time:%H:%M}-{event.end_time:%H:%M}"


@ft.control
class CalendarWidget(ft.Container):
    def init(self) -> None:
        self._signature: tuple | None = None
        self._list = ft.ListView(expand=True, spacing=3)
        self.expand = True
        self.content = self._list
        self._render([], date.today())

    def set_events(self, events: list[CalendarEvent]) -> None:
        today = datetime.now().astimezone().date()
        signature = (
            today,
            tuple((e.title, e.start_time, e.end_time, e.all_day) for e in events),
        )
        if signature == self._signature:
            return
        self._signature = signature
        self._render(events, today)

    def _render(self, events: list[CalendarEvent], today: date) -> None:
        rows: list[ft.Control] = []
        if not events:
            rows.append(ft.Text("No upcoming events", size=10, color=ft.Colors.GREY_500))
        current_day: date | None = None
        for event in events:
            day = event.start_time.date()
            if day != current_day:
                current_day = day
                is_today = day == today
                rows.append(
                    ft.Text(
                        _day_label(day, today).upper(),
                        size=9,
                        weight=ft.FontWeight.BOLD,
                        color=ft.Colors.INDIGO_200 if is_today else ft.Colors.GREY_500,
                    )
                )
            rows.append(self._event_row(event, dimmed=day != today))
        self._list.controls = rows

    @staticmethod
    def _event_row(event: CalendarEvent, dimmed: bool) -> ft.Control:
        accent = _accent_for(event.title)
        return ft.Container(
            padding=ft.Padding.symmetric(vertical=3, horizontal=6),
            border_radius=ft.BorderRadius.all(6),
            bgcolor="#1D2130" if not dimmed else "#161925",
            border=ft.Border.only(left=ft.BorderSide(3, accent)),
            content=ft.Row(
                spacing=6,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Text(
                        _time_label(event),
                        size=9,
                        width=62,
                        color=ft.Colors.GREY_400,
                    ),
                    ft.Text(
                        event.title,
                        size=11,
                        expand=True,
                        max_lines=1,
                        overflow=ft.TextOverflow.ELLIPSIS,
                        weight=ft.FontWeight.W_500,
                        color=ft.Colors.GREY_300 if dimmed else ft.Colors.WHITE,
                    ),
                ],
            ),
        )
