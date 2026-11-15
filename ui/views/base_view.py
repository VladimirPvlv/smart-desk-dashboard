"""Base class for the three always-mounted mode screens."""

from __future__ import annotations

from dataclasses import field
from typing import Any

import flet as ft
from flet.controls.base_control import skip_field


@ft.control
class BaseModeView(ft.Container):
    """Screen container that stays mounted (hidden via ``visible``) to keep its state.

    Subclasses implement ``build_content`` and ``sync_from_state``. Hidden views
    still update their controls in memory when state changes, but the (expensive)
    client redraw is deferred until the tab becomes visible again.
    """

    app_state: Any = skip_field()
    subscribed_topics: tuple[str, ...] = ()
    expand: bool | int | None = True
    padding: ft.Padding = field(default_factory=lambda: ft.Padding.all(16))

    def init(self) -> None:
        self._needs_sync: bool = False
        self.content = self.build_content()
        self.sync_from_state()

    def did_mount(self) -> None:
        if self.app_state is None:
            return
        for topic in self.subscribed_topics:
            self.app_state.subscribe(topic, self._on_state_changed)
        # Catch up on anything published before we were mounted (no update(): the
        # initial render that follows mounting will include these values).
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
                # Session was closed / garbage-collected; stop listeners & background tasks.
                self.will_unmount()
                if self.parent is not None and hasattr(self.parent, "will_unmount"):
                    self.parent.will_unmount()
        else:
            self._needs_sync = True  # redraw when the tab is shown again

    def mark_active(self, is_active: bool) -> None:
        self.visible = is_active
        if is_active and self._needs_sync:
            self._needs_sync = False
            self.sync_from_state()
