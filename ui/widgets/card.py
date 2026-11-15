"""Shared dashboard card helpers."""

from __future__ import annotations

import flet as ft

CARD_BG = "#171A23"
CARD_BORDER = "#2A3042"


def format_mm_ss(total_seconds: int) -> str:
    minutes, seconds = divmod(max(0, total_seconds), 60)
    return f"{minutes:02d}:{seconds:02d}"


def build_card(
    title: str,
    icon: ft.IconData,
    subtitle: str | ft.Control | None = None,
    body: ft.Control | None = None,
    expand: bool | int = False,
) -> ft.Container:
    """Consistent touch-friendly dashboard card."""
    controls: list[ft.Control] = [
        ft.Row(
            spacing=10,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Icon(icon, size=22, color=ft.Colors.INDIGO_300),
                ft.Text(title, size=16, weight=ft.FontWeight.W_600, color=ft.Colors.WHITE),
            ],
        )
    ]
    if isinstance(subtitle, str):
        controls.append(ft.Text(subtitle, size=13, color=ft.Colors.GREY_400))
    elif subtitle is not None:
        controls.append(subtitle)
    if body is not None:
        controls.append(body)

    return ft.Container(
        expand=expand,
        padding=ft.Padding.all(16),
        bgcolor=CARD_BG,
        border=ft.Border.all(1, CARD_BORDER),
        border_radius=ft.BorderRadius.all(14),
        content=ft.Column(spacing=10, expand=bool(expand), controls=controls),
    )
