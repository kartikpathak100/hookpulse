"""Application entrypoint for HookPulse (iOS, Android, macOS, Windows, Linux, Web)."""

import flet as ft

from hookpulse.ui import create_app


def main(page: ft.Page) -> None:
    """Launch the HookPulse Flet application."""
    create_app(page)


if __name__ == "__main__":
    ft.run(main)
