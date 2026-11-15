"""Compact live latency chart for Frankfurt & Belgium datacenters (480x320)."""

from __future__ import annotations

import flet as ft
import flet_charts as fch

from state.models import PING_HISTORY_LEN, PING_LOST, PingState

FRANKFURT_COLOR = ft.Colors.ORANGE_400
BELGIUM_COLOR = ft.Colors.RED_400
_AXIS_TEXT = ft.Colors.GREY_500
_MIN_Y_MAX = 60


def _nice_ceiling(value: float) -> int:
    return max(_MIN_Y_MAX, int(-(-value // 20) * 20))


def _points(history: list[int]) -> list[fch.LineChartDataPoint]:
    offset = PING_HISTORY_LEN - len(history)
    return [
        fch.LineChartDataPoint(offset + i, value)
        for i, value in enumerate(history)
        if value != PING_LOST
    ]


def _ms_text(value: int) -> str:
    return "--" if value == PING_LOST else f"{value}ms"


@ft.control
class PingGraphWidget(ft.Container):
    def init(self) -> None:
        self._max_y = _MIN_Y_MAX
        self.expand = True

        self._frankfurt_label = ft.Text(size=10, weight=ft.FontWeight.W_600, color=FRANKFURT_COLOR)
        self._belgium_label = ft.Text(size=10, weight=ft.FontWeight.W_600, color=BELGIUM_COLOR)
        self._note = ft.Text(size=9, color=ft.Colors.RED_300, no_wrap=True)

        self._frankfurt_series = fch.LineChartData(
            points=[], color=FRANKFURT_COLOR, stroke_width=2, curved=True
        )
        self._belgium_series = fch.LineChartData(
            points=[], color=BELGIUM_COLOR, stroke_width=2, curved=True
        )
        self._chart = fch.LineChart(
            expand=True,
            data_series=[self._frankfurt_series, self._belgium_series],
            min_x=0,
            max_x=PING_HISTORY_LEN - 1,
            min_y=0,
            max_y=self._max_y,
            interactive=False,
            left_axis=self._left_axis(self._max_y),
            horizontal_grid_lines=fch.ChartGridLines(color="#2A3042", width=1),
        )
        self.content = ft.Column(
            expand=True,
            spacing=2,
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
                self._chart,
            ],
        )

    def sync(self, ping: PingState) -> None:
        self._frankfurt_label.value = _ms_text(ping.frankfurt_ms)
        self._belgium_label.value = _ms_text(ping.belgium_ms)
        self._note.value = ping.error or ""

        self._frankfurt_series.points = _points(ping.frankfurt_history)
        self._belgium_series.points = _points(ping.belgium_history)

        peak = max([*ping.frankfurt_history, *ping.belgium_history, 0])
        max_y = _nice_ceiling(peak * 1.15)
        if max_y != self._max_y:
            self._max_y = max_y
            self._chart.max_y = max_y
            self._chart.left_axis = self._left_axis(max_y)

    @staticmethod
    def _left_axis(max_y: int) -> fch.ChartAxis:
        return fch.ChartAxis(
            label_size=24,
            labels=[
                fch.ChartAxisLabel(
                    value=v, label=ft.Text(str(v), size=8, color=_AXIS_TEXT)
                )
                for v in (0, max_y // 2, max_y)
            ],
        )
