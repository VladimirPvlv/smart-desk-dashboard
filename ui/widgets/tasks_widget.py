"""Compact Google Tasks checklist for 480x320 screen."""

from __future__ import annotations

from collections.abc import Callable

import flet as ft

from state.models import TaskItem

ToggleHandler = Callable[[str, bool], None]


def _label_style(done: bool) -> ft.TextStyle:
    return ft.TextStyle(
        size=11,
        color=ft.Colors.GREY_600 if done else ft.Colors.WHITE,
        decoration=ft.TextDecoration.LINE_THROUGH if done else ft.TextDecoration.NONE,
    )


@ft.control
class TasksWidget(ft.Container):
    def init(self) -> None:
        self._signature: tuple | None = None
        self._toggle_handler: ToggleHandler | None = None
        self._list = ft.ListView(expand=True, spacing=0)
        self.expand = True
        self.content = self._list
        self._render([])

    def set_toggle_handler(self, handler: ToggleHandler | None) -> None:
        self._toggle_handler = handler

    def set_tasks(self, tasks: list[TaskItem]) -> None:
        signature = tuple((t.id, t.title, t.is_completed) for t in tasks)
        if signature == self._signature:
            return
        self._signature = signature
        self._render(tasks)

    def _render(self, tasks: list[TaskItem]) -> None:
        if not tasks:
            self._list.controls = [ft.Text("All caught up", size=10, color=ft.Colors.GREY_500)]
            return
        self._list.controls = [self._task_row(t) for t in tasks]

    def _task_row(self, task: TaskItem) -> ft.Control:
        def on_change(e: ft.ControlEvent) -> None:
            done = bool(e.control.value)
            e.control.label_style = _label_style(done)
            e.control.update()
            task.is_completed = done
            self._signature = None
            if self._toggle_handler is not None:
                self._toggle_handler(task.id, done)

        return ft.Container(
            padding=ft.Padding.symmetric(vertical=1),
            content=ft.Checkbox(
                label=task.title,
                value=task.is_completed,
                label_style=_label_style(task.is_completed),
                scale=0.85,
                on_change=on_change,
            ),
        )
