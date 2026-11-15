"""Shared helpers for the music widgets."""

from __future__ import annotations

import re

import flet as ft

_SIZE_SUFFIX = re.compile(r"=[wsh]\d+(-[a-z]\d+)*[^/]*$")


def sized_art_url(url: str | None, size: int) -> str | None:
    """Ask Google's image CDN for a square crop of ``size`` px (no-op for other hosts)."""
    if not url:
        return None
    if "googleusercontent.com" in url or "ggpht.com" in url:
        base = _SIZE_SUFFIX.sub("", url)
        return f"{base}=w{size}-h{size}-l90-rj"
    return url


def make_art_box(size: int, radius: int) -> ft.Container:
    """Rounded square that shows a music-note placeholder until art is set."""
    return ft.Container(
        width=size,
        height=size,
        border_radius=ft.BorderRadius.all(radius),
        bgcolor="#222738",
        clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
        alignment=ft.Alignment.CENTER,
        content=ft.Icon(ft.Icons.MUSIC_NOTE, size=size // 2, color=ft.Colors.GREY_700),
    )


def set_art(box: ft.Container, url: str | None, size: int) -> None:
    """Swap the art box content (no ``update()``); skips work if the URL is unchanged."""
    if getattr(box, "_art_url", None) == url:
        return
    box._art_url = url
    if url:
        box.content = ft.Image(src=url, width=size, height=size, fit=ft.BoxFit.COVER)
    else:
        box.content = ft.Icon(ft.Icons.MUSIC_NOTE, size=size // 2, color=ft.Colors.GREY_700)
