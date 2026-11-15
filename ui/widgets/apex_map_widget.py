"""Compact Apex map rotation widget for 480x320 screen."""

from __future__ import annotations

import flet as ft

from state.models import ApexState
from ui.widgets.card import format_mm_ss

APEX_RED = "#E8453C"
_WARNING_SEC = 5 * 60


@ft.control
class ApexMapWidget(ft.Container):
    """Compact map rotation display without heavy background images."""

    def init(self) -> None:
        self.expand = True
        self.padding = ft.Padding.symmetric(vertical=4, horizontal=6)
        self.border_radius = ft.BorderRadius.all(6)
        self.bgcolor = "#10131B"

        self._mode = ft.Text(
            "BATTLE ROYALE",
            size=9,
            weight=ft.FontWeight.BOLD,
            color=APEX_RED,
        )
        self._map_name = ft.Text(
            "—",
            size=13,
            weight=ft.FontWeight.W_700,
            color=ft.Colors.WHITE,
            max_lines=1,
            overflow=ft.TextOverflow.ELLIPSIS,
        )
        self._timer_label = ft.Text("ROTATION IN", size=9, color=ft.Colors.GREY_400)
        self._timer = ft.Text(
            "00:00",
            size=20,
            weight=ft.FontWeight.W_800,
            color=ft.Colors.WHITE,
        )
        self._next = ft.Text(
            size=10,
            color=ft.Colors.GREY_300,
            weight=ft.FontWeight.W_500,
            max_lines=1,
            overflow=ft.TextOverflow.ELLIPSIS,
        )
        self._note = ft.Text(
            size=9,
            color=ft.Colors.AMBER_400,
            max_lines=2,
            overflow=ft.TextOverflow.ELLIPSIS,
        )

        self.content = ft.Column(
            expand=True,
            spacing=2,
            scroll=ft.ScrollMode.AUTO,
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            controls=[
                ft.Column(spacing=1, controls=[self._mode, self._map_name]),
                ft.Row(
                    spacing=6,
                    vertical_alignment=ft.CrossAxisAlignment.BASELINE,
                    controls=[self._timer, self._timer_label],
                ),
                ft.Column(
                    spacing=1,
                    controls=[
                        ft.Divider(height=1, color="#2A3042"),
                        self._next,
                        self._note,
                    ],
                ),
            ],
        )

    def sync(self, apex: ApexState) -> None:
        """Copy state into controls. Does not call ``update()``."""
        self._map_name.value = apex.current_map.name
        self._timer.value = format_mm_ss(apex.remaining_sec)
        self._timer.color = (
            APEX_RED if 0 < apex.remaining_sec <= _WARNING_SEC else ft.Colors.WHITE
        )
        self._next.value = f"Next: {apex.next_map.name}" if apex.next_map.name != "—" else ""
        self._note.value = apex.error or ""
        self._note.color = ft.Colors.RED_300 if apex.status == "error" else ft.Colors.AMBER_400
