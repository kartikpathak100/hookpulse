"""Smoke tests for Flet UI module imports, responsive helpers, and widget builders."""

import flet as ft

import main as app_main
from hookpulse.ui import Palette, is_compact_width, pill_badge, score_color, styled_card


def test_ui_helpers_and_entrypoint_import() -> None:
    assert callable(app_main.main)

    assert is_compact_width(390) is True
    assert is_compact_width(719) is True
    assert is_compact_width(720) is False
    assert is_compact_width(1280) is False
    assert is_compact_width(None) is False

    assert score_color(85) == Palette.EMERALD
    assert score_color(70) == Palette.CYAN
    assert score_color(52) == Palette.AMBER
    assert score_color(30) == Palette.ROSE

    card = styled_card(ft.Text("Hello"), col={"xs": 12, "md": 6})
    badge = pill_badge("PRO", Palette.PRIMARY)
    assert isinstance(card, ft.Container)
    assert isinstance(badge, ft.Container)
