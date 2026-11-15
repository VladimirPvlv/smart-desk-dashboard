"""Gaming Mode / Apex Hub (480x320): map rotation, datacenter ping graph, laptop telemetry."""

from __future__ import annotations

import flet as ft

from state.app_state import TOPIC_APEX, TOPIC_PING
from ui.views.base_view import BaseModeView
from ui.widgets.apex_map_widget import ApexMapWidget
from ui.widgets.card import build_card
from ui.widgets.ping_graph_widget import PingGraphWidget


@ft.control
class GamingModeView(BaseModeView):
    subscribed_topics: tuple[str, ...] = (TOPIC_APEX, TOPIC_PING)

    def build_content(self) -> ft.Control:
        self._apex = ApexMapWidget()
        self._ping = PingGraphWidget()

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
        telemetry_card = build_card(
            title="ROG Strix Telemetry",
            icon=ft.Icons.MEMORY,
            subtitle="UDP CPU/GPU temps & load.",
        )
        return ft.Column(
            expand=True,
            spacing=5,
            controls=[
                ft.Row(expand=True, spacing=5, controls=[map_card, ping_card]),
                telemetry_card,
            ],
        )

    def sync_from_state(self) -> None:
        if self.app_state is None:
            return
        self._apex.sync(self.app_state.apex)
        self._ping.sync(self.app_state.ping)
