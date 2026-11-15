"""Gaming Mode / Apex Hub (480x320): map rotation, datacenter ping graph, laptop telemetry."""

from __future__ import annotations

import flet as ft

from state.app_state import TOPIC_APEX, TOPIC_PING, TOPIC_TELEMETRY
from ui.views.base_view import BaseModeView
from ui.widgets.apex_map_widget import ApexMapWidget
from ui.widgets.card import CARD_BG, build_card
from ui.widgets.ping_graph_widget import PingGraphWidget


def _format_temp(value: int | str) -> str:
    if isinstance(value, int):
        return f"{value}°C"
    if isinstance(value, str) and value.strip() and value.strip().upper() != "N/A":
        return f"{value.strip()}°C"
    return "N/A"


def _temp_color(value: int | str) -> str:
    if not isinstance(value, int):
        return ft.Colors.GREY_400
    if value >= 85:
        return ft.Colors.RED_400
    if value >= 75:
        return ft.Colors.ORANGE_300
    return ft.Colors.GREEN_300


@ft.control
class GamingModeView(BaseModeView):
    subscribed_topics: tuple[str, ...] = (TOPIC_APEX, TOPIC_PING, TOPIC_TELEMETRY)

    def build_content(self) -> ft.Control:
        self._apex = ApexMapWidget()
        self._ping = PingGraphWidget()

        self._cpu_text = ft.Text(
            "CPU: N/A",
            size=12,
            weight=ft.FontWeight.W_600,
            color=ft.Colors.GREY_400,
        )
        self._gpu_text = ft.Text(
            "GPU: N/A",
            size=12,
            weight=ft.FontWeight.W_600,
            color=ft.Colors.GREY_400,
        )

        map_card = build_card(
            title="Map Rotation",
            icon=ft.Icons.MAP_OUTLINED,
            body=self._apex,
            expand=2,
        )
        ping_card = build_card(
            title="EU Ping",
            icon=ft.Icons.SHOW_CHART,
            body=self._ping,
            expand=3,
        )

        # Ultra-compact single-line telemetry bar (~26px tall) so the 480x320 screen
        # gives maximum vertical room to the Apex map rotation and ping graph cards.
        telemetry_bar = ft.Container(
            bgcolor=CARD_BG,
            border_radius=6,
            padding=ft.Padding.symmetric(horizontal=8, vertical=4),
            content=ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Row(
                        spacing=5,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[
                            ft.Icon(ft.Icons.MEMORY, size=13, color=ft.Colors.INDIGO_300),
                            ft.Text(
                                "ROG Strix",
                                size=11,
                                weight=ft.FontWeight.W_600,
                                color=ft.Colors.GREY_300,
                            ),
                        ],
                    ),
                    ft.Row(
                        spacing=6,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[
                            self._cpu_text,
                            ft.Text("|", size=12, color=ft.Colors.GREY_600),
                            self._gpu_text,
                        ],
                    ),
                ],
            ),
        )

        return ft.Column(
            expand=True,
            spacing=4,
            controls=[
                ft.Row(expand=True, spacing=5, controls=[map_card, ping_card]),
                telemetry_bar,
            ],
        )

    def sync_from_state(self) -> None:
        if self.app_state is None:
            return
        self._apex.sync(self.app_state.apex)
        self._ping.sync(self.app_state.ping)

        tel = self.app_state.telemetry
        self._cpu_text.value = f"CPU: {_format_temp(tel.cpu_temp)}"
        self._cpu_text.color = _temp_color(tel.cpu_temp)
        self._gpu_text.value = f"GPU: {_format_temp(tel.gpu_temp)}"
        self._gpu_text.color = _temp_color(tel.gpu_temp)
