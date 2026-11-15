"""Base class for the three always-mounted mode screens (compact 480x320 layout)."""

from __future__ import annotations

from dataclasses import field
from typing import Any

import flet as ft
from flet.controls.base_control import skip_field


@ft.control
class BaseModeView(ft.Container):
    """Screen container that stays mounted (hidden via ``visible``) to keep its state."""

    app_state: Any = skip_field()
    subscribed_topics: tuple[str, ...] = ()
    expand: bool | int | None = True
    padding: ft.Padding = field(default_factory=lambda: ft.Padding.all(6))

    def init(self) -> None:
        self._needs_sync: bool = False
        self.content = self.build_content()
        self.sync_from_state()

    def did_mount(self) -> None:
        if self.app_state is None:
            return
        for topic in self.subscribed_topics:
            self.app_state.subscribe(topic, self._on_state_changed)
        self.sync_from_state()

    def will_unmount(self) -> None:
        if self.app_state is None:
            return
        for topic in self.subscribed_topics:
            self.app_state.unsubscribe(topic, self._on_state_changed)

    def build_content(self) -> ft.Control:
        raise NotImplementedError

    def sync_from_state(self) -> None:
        """Copy AppState into control properties. Must NOT call ``update()``."""

    def _on_state_changed(self) -> None:
        self.sync_from_state()
        if self.page is None:
            return
        if self.visible:
            self._needs_sync = False
            try:
                self.update()
            except RuntimeError:
                self.will_unmount()
                if self.parent is not None and hasattr(self.parent, "will_unmount"):
                    self.parent.will_unmount()
        else:
            self._needs_sync = True

    def mark_active(self, is_active: bool) -> None:
        self.visible = is_active
        if is_active and self._needs_sync:
            self._needs_sync = False
            self.sync_from_state()
