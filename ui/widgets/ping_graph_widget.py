"""Live latency chart for the Frankfurt and Belgium datacenters."""

from __future__ import annotations

import flet as ft
import flet_charts as fch

from state.models import PING_HISTORY_LEN, PING_LOST, PingState

FRANKFURT_COLOR = ft.Colors.ORANGE_400
BELGIUM_COLOR = ft.Colors.RED_400
_AXIS_TEXT = ft.Colors.GREY_500
_MIN_Y_MAX = 60  # never zoom the y-axis below 0-60 ms


def _nice_ceiling(value: float) -> int:
    """Round up to a tidy axis maximum (multiples of 20 ms, minimum 60)."""
    return max(_MIN_Y_MAX, int(-(-value // 20) * 20))


def _points(history: list[int]) -> list[fch.LineChartDataPoint]:
    """Right-align the history on a fixed x-range; lost samples leave a gap in x."""
    offset = PING_HISTORY_LEN - len(history)
    return [
        fch.LineChartDataPoint(offset + i, value)
        for i, value in enumerate(history)
        if value != PING_LOST
    ]


def _ms_text(value: int) -> str:
    return "-- ms" if value == PING_LOST else f"{value} ms"


@ft.control
class PingGraphWidget(ft.Container):
    """Presentation only; the owning view subscribes to ``TOPIC_PING`` and calls ``sync``."""

    def init(self) -> None:
        self._max_y = _MIN_Y_MAX
        self.expand = True

        self._frankfurt_label = ft.Text(size=13, weight=ft.FontWeight.W_600, color=FRANKFURT_COLOR)
        self._belgium_label = ft.Text(size=13, weight=ft.FontWeight.W_600, color=BELGIUM_COLOR)
        self._note = ft.Text(size=12, color=ft.Colors.RED_300)

        self._frankfurt_series = fch.LineChartData(
            points=[], color=FRANKFURT_COLOR, stroke_width=3, curved=True
        )
        self._belgium_series = fch.LineChartData(
            points=[], color=BELGIUM_COLOR, stroke_width=3, curved=True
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
            spacing=6,
            controls=[
                ft.Row(
                    spacing=18,
                    controls=[
                        ft.Row(
                            spacing=6,
                            controls=[
                                ft.Icon(ft.Icons.CIRCLE, size=10, color=FRANKFURT_COLOR),
                                ft.Text("Frankfurt", size=13, color=ft.Colors.GREY_300),
                                self._frankfurt_label,
                            ],
                        ),
                        ft.Row(
                            spacing=6,
                            controls=[
                                ft.Icon(ft.Icons.CIRCLE, size=10, color=BELGIUM_COLOR),
                                ft.Text("Belgium", size=13, color=ft.Colors.GREY_300),
                                self._belgium_label,
                            ],
                        ),
                    ],
                ),
                self._chart,
                self._note,
            ],
        )

    def sync(self, ping: PingState) -> None:
        """Copy state into controls. Does not call ``update()``."""
        self._frankfurt_label.value = _ms_text(ping.frankfurt_ms)
        self._belgium_label.value = _ms_text(ping.belgium_ms)
        self._note.value = ping.error or ""

        self._frankfurt_series.points = _points(ping.frankfurt_history)
        self._belgium_series.points = _points(ping.belgium_history)

        peak = max([*ping.frankfurt_history, *ping.belgium_history, 0])
        max_y = _nice_ceiling(peak * 1.15)
        if max_y != self._max_y:  # only rebuild the axis labels when the scale changes
            self._max_y = max_y
            self._chart.max_y = max_y
            self._chart.left_axis = self._left_axis(max_y)

    @staticmethod
    def _left_axis(max_y: int) -> fch.ChartAxis:
        return fch.ChartAxis(
            label_size=38,
            labels=[
                fch.ChartAxisLabel(
                    value=v, label=ft.Text(str(v), size=10, color=_AXIS_TEXT)
                )
                for v in (0, max_y // 2, max_y)
            ],
        )
