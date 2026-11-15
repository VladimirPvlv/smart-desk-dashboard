"""Shared dashboard card helpers (scaled for 480x320 screen)."""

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
    """Compact touch-friendly dashboard card for 480x320 resolution."""
    header_items: list[ft.Control] = [
        ft.Icon(icon, size=14, color=ft.Colors.INDIGO_300),
        ft.Text(
            title,
            size=11,
            weight=ft.FontWeight.W_600,
            color=ft.Colors.WHITE,
            no_wrap=True,
            overflow=ft.TextOverflow.ELLIPSIS,
        ),
    ]
    if isinstance(subtitle, ft.Control):
        header_items.append(ft.Container(expand=True))
        header_items.append(subtitle)

    controls: list[ft.Control] = [
        ft.Row(
            spacing=5,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=header_items,
        )
    ]
    if isinstance(subtitle, str):
        controls.append(
            ft.Text(
                subtitle,
                size=10,
                color=ft.Colors.GREY_400,
                max_lines=2,
                overflow=ft.TextOverflow.ELLIPSIS,
            )
        )
    if body is not None:
        controls.append(body)

    return ft.Container(
        expand=expand,
        padding=ft.Padding.all(6),
        bgcolor=CARD_BG,
        border=ft.Border.all(1, CARD_BORDER),
        border_radius=ft.BorderRadius.all(8),
        content=ft.Column(
            spacing=4,
            expand=bool(expand),
            scroll=ft.ScrollMode.AUTO if not expand else None,
            controls=controls,
        ),
    )
