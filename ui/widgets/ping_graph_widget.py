"""Compact live latency chart for Frankfurt & Belgium datacenters (480x320).

Uses pure core Flet controls (no external Flutter binary extensions required),
ensuring 100% compatibility with ``flet-desktop-light`` on Raspberry Pi ARM64.
"""

from __future__ import annotations

import flet as ft

from state.models import PING_LOST, PingState

FRANKFURT_COLOR = ft.Colors.ORANGE_400
BELGIUM_COLOR = ft.Colors.RED_400
_AXIS_TEXT = ft.Colors.GREY_500
_MIN_Y_MAX = 60
_VISIBLE_SAMPLES = 15
_CHART_HEIGHT = 72


def _nice_ceiling(value: float) -> int:
    return max(_MIN_Y_MAX, int(-(-value // 20) * 20))


def _ms_text(value: int) -> str:
    return "--" if value == PING_LOST else f"{value}ms"


def _bar_height(value: int, max_y: int) -> int:
    if value <= 0 or max_y <= 0:
        return 2
    ratio = min(1.0, max(0.05, value / max_y))
    return max(2, int(round(ratio * _CHART_HEIGHT)))


@ft.control
class PingGraphWidget(ft.Container):
    def init(self) -> None:
        self._max_y = _MIN_Y_MAX
        self.expand = True

        self._frankfurt_label = ft.Text(
            "--", size=10, weight=ft.FontWeight.W_600, color=FRANKFURT_COLOR
        )
        self._belgium_label = ft.Text(
            "--", size=10, weight=ft.FontWeight.W_600, color=BELGIUM_COLOR
        )
        self._note = ft.Text(size=9, color=ft.Colors.RED_300, no_wrap=True)

        self._top_axis_label = ft.Text(str(self._max_y), size=8, color=_AXIS_TEXT)
        self._mid_axis_label = ft.Text(str(self._max_y // 2), size=8, color=_AXIS_TEXT)

        self._fra_bars: list[ft.Container] = []
        self._bel_bars: list[ft.Container] = []
        slot_columns: list[ft.Control] = []

        for _ in range(_VISIBLE_SAMPLES):
            fra_bar = ft.Container(
                width=4,
                height=2,
                bgcolor="#2A3042",
                border_radius=2,
            )
            bel_bar = ft.Container(
                width=4,
                height=2,
                bgcolor="#2A3042",
                border_radius=2,
            )
            self._fra_bars.append(fra_bar)
            self._bel_bars.append(bel_bar)
            slot_columns.append(
                ft.Row(
                    spacing=1,
                    vertical_alignment=ft.CrossAxisAlignment.END,
                    controls=[fra_bar, bel_bar],
                )
            )

        self._bars_row = ft.Row(
            expand=True,
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.END,
            controls=slot_columns,
        )

        chart_box = ft.Container(
            expand=True,
            height=_CHART_HEIGHT + 8,
            bgcolor="#141822",
            border_radius=6,
            padding=ft.Padding.symmetric(horizontal=4, vertical=4),
            content=ft.Row(
                expand=True,
                spacing=4,
                controls=[
                    ft.Column(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        horizontal_alignment=ft.CrossAxisAlignment.END,
                        width=20,
                        controls=[
                            self._top_axis_label,
                            self._mid_axis_label,
                            ft.Text("0", size=8, color=_AXIS_TEXT),
                        ],
                    ),
                    self._bars_row,
                ],
            ),
        )

        self.content = ft.Column(
            expand=True,
            spacing=3,
            controls=[
                ft.Row(
                    spacing=8,
                    controls=[
                        ft.Row(
                            spacing=3,
                            controls=[
                                ft.Icon(ft.Icons.CIRCLE, size=7, color=FRANKFURT_COLOR),
                                ft.Text("FRA", size=10, color=ft.Colors.GREY_300),
                                self._frankfurt_label,
                            ],
                        ),
                        ft.Row(
                            spacing=3,
                            controls=[
                                ft.Icon(ft.Icons.CIRCLE, size=7, color=BELGIUM_COLOR),
                                ft.Text("BEL", size=10, color=ft.Colors.GREY_300),
                                self._belgium_label,
                            ],
                        ),
                        self._note,
                    ],
                ),
                chart_box,
            ],
        )

    def sync(self, ping: PingState) -> None:
        self._frankfurt_label.value = _ms_text(ping.frankfurt_ms)
        self._belgium_label.value = _ms_text(ping.belgium_ms)
        self._note.value = ping.error or ""

        fra_tail = ping.frankfurt_history[-_VISIBLE_SAMPLES:]
        bel_tail = ping.belgium_history[-_VISIBLE_SAMPLES:]

        peak = max([*fra_tail, *bel_tail, 0])
        max_y = _nice_ceiling(peak * 1.15)
        if max_y != self._max_y:
            self._max_y = max_y
            self._top_axis_label.value = str(max_y)
            self._mid_axis_label.value = str(max_y // 2)

        fra_padded = [PING_LOST] * (_VISIBLE_SAMPLES - len(fra_tail)) + list(fra_tail)
        bel_padded = [PING_LOST] * (_VISIBLE_SAMPLES - len(bel_tail)) + list(bel_tail)

        for idx in range(_VISIBLE_SAMPLES):
            fv = fra_padded[idx]
            bv = bel_padded[idx]
            self._fra_bars[idx].height = _bar_height(fv, self._max_y)
            self._fra_bars[idx].bgcolor = (
                FRANKFURT_COLOR if fv != PING_LOST else "#2A3042"
            )
            self._bel_bars[idx].height = _bar_height(bv, self._max_y)
            self._bel_bars[idx].bgcolor = (
                BELGIUM_COLOR if bv != PING_LOST else "#2A3042"
            )
