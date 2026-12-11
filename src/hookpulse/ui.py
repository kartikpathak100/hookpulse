"""Responsive cross-device Flutter UI for HookPulse built with Flet 1.x."""

from __future__ import annotations

import asyncio
from pathlib import Path

import flet as ft

from hookpulse.engine import (
    PLATFORMS,
    SAMPLE_SCRIPTS,
    AuditResult,
    ComparisonResult,
    Diagnostic,
    SentenceBeat,
    analyze_script,
    compare_variants,
    rewrite_with_byok,
    tokenize_words,
)
from hookpulse.storage import (
    FREE_DAILY_AUDIT_LIMIT,
    FREE_MAX_DRAFTS,
    DraftRecord,
    HookPulseStore,
    export_audit_markdown,
    export_vault_json,
)


class Palette:
    """High-contrast dark-mode design tokens."""

    BG = "#090B10"
    CARD = "#121620"
    SURFACE_ALT = "#1A2030"
    BORDER = "#242C40"
    PRIMARY = "#6366F1"
    CYAN = "#22D3EE"
    EMERALD = "#10B981"
    AMBER = "#F59E0B"
    ROSE = "#F43F5E"
    TEXT = "#F8FAFC"
    MUTED = "#94A3B8"
    SUBTLE = "#64748B"


def score_color(score: int) -> str:
    """Map a 0-100 score to semantic status color."""
    if score >= 80:
        return Palette.EMERALD
    if score >= 62:
        return Palette.CYAN
    if score >= 48:
        return Palette.AMBER
    return Palette.ROSE


def is_compact_width(width: float | int | None) -> bool:
    """Return True for phone/compact viewports (< 720px)."""
    if width is None:
        return False
    return float(width) < 720.0


def styled_card(
    content: ft.Control,
    padding: int = 16,
    bgcolor: str = Palette.CARD,
    border_color: str = Palette.BORDER,
    col: dict[str, int] | int | None = None,
) -> ft.Container:
    """Create a sleek dark card container with crisp 1px border."""
    kwargs: dict = {
        "content": content,
        "padding": ft.Padding.all(padding),
        "bgcolor": bgcolor,
        "border": ft.Border.all(1, border_color),
        "border_radius": ft.BorderRadius.all(14),
    }
    if col is not None:
        kwargs["col"] = col
    return ft.Container(**kwargs)


def pill_badge(label: str, color: str, text_color: str = Palette.TEXT) -> ft.Container:
    """Compact status pill."""
    return ft.Container(
        content=ft.Text(label, size=11, weight=ft.FontWeight.W_600, color=text_color),
        padding=ft.Padding.symmetric(horizontal=10, vertical=4),
        bgcolor=color,
        border_radius=ft.BorderRadius.all(20),
    )


class HookPulseApp:
    """Main Flet application controller managing 4 responsive views and local state."""

    def __init__(self, page: ft.Page, store: HookPulseStore | None = None) -> None:
        self.page = page
        self.store = store or HookPulseStore()

        self.clipboard = ft.Clipboard()
        self.page.services.append(self.clipboard)

        self.active_tab: int = 0
        self.selected_platform: str = "short_form"
        self.current_draft_id: int | None = None
        self.current_draft_title: str = ""
        self.current_audit: AuditResult = analyze_script(
            SAMPLE_SCRIPTS["viral"]["text"],
            platform_id="short_form",
        )
        self.ab_result: ComparisonResult | None = None
        self.is_rewriting: bool = False

        self.vault_search_query: str = ""
        self.vault_platform_filter: str = "all"

        self._init_controls()
        self._configure_page()
        self._render_shell()

    def _configure_page(self) -> None:
        self.page.title = "HookPulse — AI Hook & Retention Studio"
        self.page.bgcolor = Palette.BG
        self.page.padding = 0
        self.page.theme_mode = ft.ThemeMode.DARK
        self.page.theme = ft.Theme(
            color_scheme_seed=Palette.PRIMARY,
            use_material3=True,
        )
        self.page.on_resized = self._on_page_resized

    def _init_controls(self) -> None:
        self.script_field = ft.TextField(
            value=SAMPLE_SCRIPTS["viral"]["text"],
            hint_text="Paste your YouTube intro, Reel/TikTok script, X/LinkedIn post, or cold pitch...",
            multiline=True,
            min_lines=8,
            max_lines=14,
            bgcolor=Palette.SURFACE_ALT,
            color=Palette.TEXT,
            border_color=Palette.BORDER,
            focused_border_color=Palette.PRIMARY,
            text_size=14,
            on_change=self._on_script_typing,
        )
        self.live_counter_text = ft.Text(
            self._format_live_counter(self.script_field.value or ""),
            size=12,
            color=Palette.MUTED,
        )

        # A/B Lab variant fields (2 default, expandable up to 6)
        self.ab_platform_id: str = "short_form"
        self.ab_fields: list[ft.TextField] = [
            self._make_ab_field(
                0,
                "82% of creators lose half their viewers in 3 seconds—here is the 1-line fix.",
            ),
            self._make_ab_field(
                1,
                "Hey guys, today I want to talk about how to improve your video hooks.",
            ),
        ]

        # Vault controls
        self.vault_search_field = ft.TextField(
            value="",
            hint_text="Search saved hooks & scripts...",
            prefix_icon=ft.Icons.SEARCH,
            bgcolor=Palette.SURFACE_ALT,
            color=Palette.TEXT,
            border_color=Palette.BORDER,
            focused_border_color=Palette.PRIMARY,
            on_change=self._on_vault_search_change,
            expand=True,
        )
        self.vault_filter_dropdown = ft.Dropdown(
            value="all",
            width=165,
            bgcolor=Palette.SURFACE_ALT,
            border_color=Palette.BORDER,
            options=[ft.dropdown.Option(key="all", text="All Platforms")]
            + [ft.dropdown.Option(key=p.id, text=p.short_label) for p in PLATFORMS.values()],
            on_select=self._on_vault_filter_change,
        )

        # Settings / BYOK controls
        byok = self.store.get_byok_config()
        self.byok_url_field = ft.TextField(
            label="OpenAI-Compatible / Ollama Base URL",
            value=byok.base_url,
            bgcolor=Palette.SURFACE_ALT,
            color=Palette.TEXT,
            border_color=Palette.BORDER,
        )
        self.byok_model_field = ft.TextField(
            label="Model Name",
            value=byok.model,
            bgcolor=Palette.SURFACE_ALT,
            color=Palette.TEXT,
            border_color=Palette.BORDER,
        )
        self.byok_key_field = ft.TextField(
            label="API Key (optional for local Ollama)",
            value=byok.api_key,
            password=True,
            can_reveal_password=True,
            bgcolor=Palette.SURFACE_ALT,
            color=Palette.TEXT,
            border_color=Palette.BORDER,
        )

    def _make_ab_field(self, index: int, initial_text: str = "") -> ft.TextField:
        label = f"Variant {chr(65 + index)}"
        return ft.TextField(
            label=label,
            value=initial_text,
            multiline=True,
            min_lines=3,
            max_lines=5,
            bgcolor=Palette.SURFACE_ALT,
            color=Palette.TEXT,
            border_color=Palette.BORDER,
            focused_border_color=Palette.PRIMARY,
            text_size=13,
        )

    def _format_live_counter(self, text: str) -> str:
        words = tokenize_words(text)
        profile = PLATFORMS[self.selected_platform]
        sec = (len(words) / profile.wpm) * 60.0 if words else 0.0
        return f"{len(words)} words · ~{sec:.1f}s spoken ({profile.wpm} WPM)"

    def _toast(self, message: str, color: str = Palette.CARD) -> None:
        snack = ft.SnackBar(
            content=ft.Text(message, color=Palette.TEXT),
            bgcolor=color,
            show_close_icon=True,
        )
        self.page.show_dialog(snack)

    # --- Event Handlers ---

    def _on_page_resized(self, _e: ft.ControlEvent) -> None:
        self._render_shell()

    def _on_nav_change(self, index: int) -> None:
        self.active_tab = index
        self._render_shell()

    def _on_script_typing(self, _e: ft.ControlEvent) -> None:
        self.live_counter_text.value = self._format_live_counter(self.script_field.value or "")
        self.page.update()

    def _select_platform(self, platform_id: str) -> None:
        profile = PLATFORMS[platform_id]
        if profile.pro_only and not self.store.is_pro():
            self._show_paywall_dialog(
                reason=f"'{profile.name}' pacing & hook calibration is part of HookPulse Pro."
            )
            return
        self.selected_platform = platform_id
        self.live_counter_text.value = self._format_live_counter(self.script_field.value or "")
        self._render_shell()

    def _load_sample(self, key: str) -> None:
        sample = SAMPLE_SCRIPTS[key]
        self.selected_platform = sample["platform_id"]
        self.current_draft_id = None
        self.current_draft_title = sample["title"]
        self.script_field.value = sample["text"]
        self.live_counter_text.value = self._format_live_counter(sample["text"])
        self.current_audit = analyze_script(sample["text"], platform_id=self.selected_platform)
        self._render_shell()

    def _run_audit_click(self, _e: ft.ControlEvent) -> None:
        text = (self.script_field.value or "").strip()
        if not text:
            self._toast("Paste a script or load a sample first.", Palette.AMBER)
            return
        allowed, _ = self.store.can_run_audit()
        if not allowed:
            self._show_paywall_dialog(
                reason=f"You hit today's {FREE_DAILY_AUDIT_LIMIT}/{FREE_DAILY_AUDIT_LIMIT} Free audits limit."
            )
            return
        self.store.increment_audit_count()
        self.current_audit = analyze_script(text, platform_id=self.selected_platform)
        self._render_shell()

    async def _copy_markdown_click(self, _e: ft.ControlEvent) -> None:
        if not self.store.is_pro():
            self._show_paywall_dialog(
                reason="1-Tap Markdown Report Export is a HookPulse Pro feature."
            )
            return
        md = export_audit_markdown(self.current_audit, title=self.current_draft_title)
        await self.clipboard.set(md)
        self._toast("Markdown retention report copied to clipboard.", Palette.EMERALD)

    async def _byok_rewrite_click(self, _e: ft.ControlEvent) -> None:
        if not self.store.is_pro():
            self._show_paywall_dialog(
                reason="AI Rewrite (BYOK OpenAI / OpenRouter / Local Ollama) requires Pro."
            )
            return
        text = (self.script_field.value or "").strip()
        if not text:
            self._toast("Enter a draft to rewrite first.", Palette.AMBER)
            return
        if self.is_rewriting:
            return
        self.is_rewriting = True
        self._render_shell()

        cfg = self.store.get_byok_config()
        ok, result = await asyncio.to_thread(
            rewrite_with_byok,
            text,
            self.current_audit,
            cfg.base_url,
            cfg.model,
            cfg.api_key,
        )
        self.is_rewriting = False
        if ok:
            self.script_field.value = result
            self.live_counter_text.value = self._format_live_counter(result)
            self.current_audit = analyze_script(result, platform_id=self.selected_platform)
            self._toast("Draft rewritten & re-scored!", Palette.EMERALD)
        else:
            self._toast(result, Palette.ROSE)
        self._render_shell()

    def _open_save_dialog(self, _e: ft.ControlEvent) -> None:
        text = (self.script_field.value or "").strip()
        if not text:
            self._toast("Nothing to save yet.", Palette.AMBER)
            return
        if self.current_draft_id is None and not self.store.can_save_draft():
            self._show_paywall_dialog(
                reason=f"Free tier stores up to {FREE_MAX_DRAFTS} Vault drafts. Upgrade for unlimited storage."
            )
            return

        default_title = self.current_draft_title or (text.splitlines()[0][:44] if text else "Hook Draft")
        title_input = ft.TextField(
            label="Draft Title",
            value=default_title,
            bgcolor=Palette.SURFACE_ALT,
            color=Palette.TEXT,
            border_color=Palette.BORDER,
            autofocus=True,
        )

        def save_confirm(_ev: ft.ControlEvent) -> None:
            audit = analyze_script(text, platform_id=self.selected_platform)
            saved_id = self.store.save_draft(
                title=title_input.value or default_title,
                platform_id=self.selected_platform,
                content=text,
                overall_score=audit.overall_score,
                hook_score=audit.hook_score,
                word_count=audit.word_count,
                draft_id=self.current_draft_id,
            )
            self.current_draft_id = saved_id
            self.current_draft_title = title_input.value or default_title
            self.current_audit = audit
            self.page.pop_dialog()
            self._toast("Saved to local Vault.", Palette.EMERALD)
            self._render_shell()

        dlg = ft.AlertDialog(
            modal=True,
            bgcolor=Palette.CARD,
            title=ft.Text("Save Draft to Vault", weight=ft.FontWeight.BOLD),
            content=ft.Column([title_input], tight=True, width=360),
            actions=[
                ft.TextButton(content="Cancel", on_click=lambda _: self.page.pop_dialog()),
                ft.FilledButton(
                    content="Save",
                    bgcolor=Palette.PRIMARY,
                    color=Palette.TEXT,
                    on_click=save_confirm,
                ),
            ],
        )
        self.page.show_dialog(dlg)

    def _show_paywall_dialog(self, reason: str) -> None:
        def enable_demo_pro(_e: ft.ControlEvent) -> None:
            self.store.set_pro(True)
            self.page.pop_dialog()
            self._toast("Demo Pro Mode enabled! All Pro tools unlocked.", Palette.EMERALD)
            self._render_shell()

        dlg = ft.AlertDialog(
            modal=True,
            bgcolor=Palette.CARD,
            title=ft.Row(
                [
                    ft.Icon(ft.Icons.BOLT, color=Palette.CYAN),
                    ft.Text("Unlock HookPulse Pro", weight=ft.FontWeight.BOLD),
                ],
                spacing=8,
            ),
            content=ft.Column(
                [
                    ft.Text(reason, size=13, color=Palette.AMBER),
                    ft.Divider(color=Palette.BORDER),
                    ft.Text("Everything in HookPulse Pro:", weight=ft.FontWeight.W_600, size=13),
                    ft.Text("• Unlimited daily retention & hook audits", size=12, color=Palette.MUTED),
                    ft.Text("• YouTube Intro (0–30s) & Cold Pitch calibration", size=12, color=Palette.MUTED),
                    ft.Text("• A/B Hook Variant Lab (rank up to 6 variants)", size=12, color=Palette.MUTED),
                    ft.Text("• Unlimited Vault drafts + Markdown/JSON export", size=12, color=Palette.MUTED),
                    ft.Text("• Optional BYOK AI Rewrite (OpenAI / Ollama)", size=12, color=Palette.MUTED),
                    ft.Container(
                        content=ft.Text(
                            "$7.99/mo  ·  $49/yr (Save 49%)  ·  $79 Lifetime",
                            size=12,
                            weight=ft.FontWeight.BOLD,
                            color=Palette.CYAN,
                        ),
                        padding=ft.Padding.all(10),
                        bgcolor=Palette.SURFACE_ALT,
                        border_radius=ft.BorderRadius.all(8),
                    ),
                    ft.Text(
                        "Local portfolio build: toggle Demo Pro instantly below (production builds connect RevenueCat / StoreKit / Play Billing).",
                        size=11,
                        color=Palette.SUBTLE,
                    ),
                ],
                tight=True,
                spacing=6,
                width=380,
            ),
            actions=[
                ft.TextButton(content="Maybe Later", on_click=lambda _: self.page.pop_dialog()),
                ft.FilledButton(
                    content="Enable Demo Pro",
                    icon=ft.Icons.WORKSPACE_PREMIUM,
                    bgcolor=Palette.PRIMARY,
                    color=Palette.TEXT,
                    on_click=enable_demo_pro,
                ),
            ],
        )
        self.page.show_dialog(dlg)

    # --- A/B Lab Handlers ---

    def _add_ab_variant(self, _e: ft.ControlEvent) -> None:
        if len(self.ab_fields) >= 6:
            self._toast("Maximum 6 variants supported.", Palette.AMBER)
            return
        self.ab_fields.append(self._make_ab_field(len(self.ab_fields)))
        self._render_shell()

    def _remove_ab_variant(self, _e: ft.ControlEvent) -> None:
        if len(self.ab_fields) <= 2:
            return
        self.ab_fields.pop()
        self._render_shell()

    def _run_ab_compare(self, _e: ft.ControlEvent) -> None:
        if not self.store.is_pro():
            self._show_paywall_dialog("A/B Hook Variant Lab requires HookPulse Pro.")
            return
        texts = [f.value or "" for f in self.ab_fields]
        if sum(1 for t in texts if t.strip()) < 2:
            self._toast("Enter at least 2 variants to compare.", Palette.AMBER)
            return
        self.ab_result = compare_variants(texts, platform_id=self.ab_platform_id)
        self._render_shell()

    def _send_variant_to_studio(self, text: str) -> None:
        self.selected_platform = self.ab_platform_id
        self.script_field.value = text
        self.current_draft_id = None
        self.current_draft_title = ""
        self.live_counter_text.value = self._format_live_counter(text)
        self.current_audit = analyze_script(text, platform_id=self.selected_platform)
        self.active_tab = 0
        self._render_shell()

    # --- Vault Handlers ---

    def _on_vault_search_change(self, e: ft.ControlEvent) -> None:
        self.vault_search_query = e.control.value or ""
        self._render_shell()

    def _on_vault_filter_change(self, e: ft.ControlEvent) -> None:
        self.vault_platform_filter = e.control.value or "all"
        self._render_shell()

    def _load_draft_into_studio(self, draft: DraftRecord) -> None:
        self.selected_platform = draft.platform_id if draft.platform_id in PLATFORMS else "short_form"
        self.current_draft_id = draft.id
        self.current_draft_title = draft.title
        self.script_field.value = draft.content
        self.live_counter_text.value = self._format_live_counter(draft.content)
        self.current_audit = analyze_script(draft.content, platform_id=self.selected_platform)
        self.active_tab = 0
        self._render_shell()

    def _delete_draft(self, draft_id: int) -> None:
        self.store.delete_draft(draft_id)
        if self.current_draft_id == draft_id:
            self.current_draft_id = None
        self._toast("Draft deleted.", Palette.SURFACE_ALT)
        self._render_shell()

    async def _export_vault_click(self, _e: ft.ControlEvent) -> None:
        if not self.store.is_pro():
            self._show_paywall_dialog("JSON Vault Export requires HookPulse Pro.")
            return
        drafts = self.store.list_drafts()
        await self.clipboard.set(export_vault_json(drafts))
        self._toast(f"Copied {len(drafts)} draft(s) as JSON to clipboard.", Palette.EMERALD)

    # --- Settings Handlers ---

    def _toggle_demo_pro(self, e: ft.ControlEvent) -> None:
        self.store.set_pro(bool(e.control.value))
        if not self.store.is_pro() and PLATFORMS[self.selected_platform].pro_only:
            self.selected_platform = "short_form"
        self._render_shell()

    def _save_byok_settings(self, _e: ft.ControlEvent) -> None:
        self.store.set_byok_config(
            self.byok_url_field.value or "",
            self.byok_model_field.value or "",
            self.byok_key_field.value or "",
        )
        self._toast("BYOK LLM settings saved locally.", Palette.EMERALD)

    # --- View Builders ---

    def _build_header(self) -> ft.Container:
        pro = self.store.is_pro()
        _, remaining = self.store.can_run_audit()
        status_badge = (
            pill_badge("PRO ACTIVE", Palette.PRIMARY, Palette.TEXT)
            if pro
            else pill_badge(
                f"FREE · {remaining}/{FREE_DAILY_AUDIT_LIMIT} left today",
                Palette.SURFACE_ALT,
                Palette.CYAN,
            )
        )
        return ft.Container(
            padding=ft.Padding.symmetric(horizontal=20, vertical=14),
            bgcolor=Palette.CARD,
            border=ft.Border.only(bottom=ft.BorderSide(1, Palette.BORDER)),
            content=ft.Row(
                [
                    ft.Row(
                        [
                            ft.Container(
                                content=ft.Icon(ft.Icons.GRAPHIC_EQ, color=Palette.TEXT, size=18),
                                width=34,
                                height=34,
                                bgcolor=Palette.PRIMARY,
                                border_radius=ft.BorderRadius.all(10),
                                alignment=ft.Alignment.CENTER,
                            ),
                            ft.Column(
                                [
                                    ft.Text("HookPulse", size=17, weight=ft.FontWeight.BOLD, color=Palette.TEXT),
                                    ft.Text(
                                        "On-Device AI Hook & Retention Studio",
                                        size=11,
                                        color=Palette.MUTED,
                                    ),
                                ],
                                spacing=0,
                            ),
                        ],
                        spacing=10,
                    ),
                    status_badge,
                ],
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
        )

    def _build_platform_chips(self) -> ft.Row:
        pro = self.store.is_pro()
        chips: list[ft.Control] = []
        for pid, profile in PLATFORMS.items():
            selected = pid == self.selected_platform
            locked = profile.pro_only and not pro
            label = f"{profile.short_label} · PRO" if locked else profile.short_label
            chips.append(
                ft.Container(
                    content=ft.Row(
                        [
                            ft.Icon(
                                ft.Icons.LOCK_OUTLINE if locked else ft.Icons.CHECK_CIRCLE if selected else ft.Icons.RADIO_BUTTON_UNCHECKED,
                                size=14,
                                color=Palette.AMBER if locked else Palette.TEXT if selected else Palette.MUTED,
                            ),
                            ft.Text(
                                label,
                                size=12,
                                weight=ft.FontWeight.W_600 if selected else ft.FontWeight.NORMAL,
                                color=Palette.TEXT if selected else Palette.MUTED,
                            ),
                        ],
                        spacing=6,
                        tight=True,
                    ),
                    padding=ft.Padding.symmetric(horizontal=12, vertical=8),
                    bgcolor=Palette.PRIMARY if selected else Palette.SURFACE_ALT,
                    border=ft.Border.all(1, Palette.PRIMARY if selected else Palette.BORDER),
                    border_radius=ft.BorderRadius.all(20),
                    on_click=lambda _e, target=pid: self._select_platform(target),
                )
            )
        return ft.Row(chips, wrap=True, spacing=8, run_spacing=8)

    def _build_score_hero(self, audit: AuditResult) -> ft.Container:
        tone = score_color(audit.overall_score)
        profile = PLATFORMS[audit.platform_id]
        return styled_card(
            border_color=tone,
            content=ft.Column(
                [
                    ft.Row(
                        [
                            ft.Column(
                                [
                                    ft.Text("RETENTION SCORE", size=11, weight=ft.FontWeight.W_600, color=Palette.MUTED),
                                    ft.Row(
                                        [
                                            ft.Text(
                                                f"{audit.overall_score}",
                                                size=42,
                                                weight=ft.FontWeight.BOLD,
                                                color=tone,
                                            ),
                                            ft.Text("/100", size=16, color=Palette.MUTED),
                                        ],
                                        spacing=4,
                                        vertical_alignment=ft.CrossAxisAlignment.END,
                                    ),
                                ],
                                spacing=2,
                            ),
                            ft.Container(
                                content=ft.Text(
                                    audit.grade_label,
                                    size=24,
                                    weight=ft.FontWeight.BOLD,
                                    color=Palette.BG,
                                ),
                                width=52,
                                height=52,
                                bgcolor=tone,
                                border_radius=ft.BorderRadius.all(14),
                                alignment=ft.Alignment.CENTER,
                            ),
                        ],
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    ),
                    ft.ProgressBar(
                        value=audit.overall_score / 100.0,
                        color=tone,
                        bgcolor=Palette.SURFACE_ALT,
                        bar_height=8,
                        border_radius=ft.BorderRadius.all(6),
                    ),
                    ft.Row(
                        [
                            pill_badge(f"Hook {audit.hook_seconds:.1f}s", Palette.SURFACE_ALT, Palette.CYAN),
                            pill_badge(f"Total {audit.estimated_seconds:.1f}s", Palette.SURFACE_ALT, Palette.TEXT),
                            pill_badge(f"Grade {audit.reading_grade:.1f}", Palette.SURFACE_ALT, Palette.MUTED),
                            pill_badge(f"Target {profile.wpm} WPM", Palette.SURFACE_ALT, Palette.MUTED),
                        ],
                        wrap=True,
                        spacing=6,
                        run_spacing=6,
                    ),
                ],
                spacing=12,
            ),
        )

    def _build_subscore_grid(self, audit: AuditResult) -> ft.ResponsiveRow:
        metrics = [
            ("Hook", audit.hook_score, "First 3s tension"),
            ("Clarity", audit.clarity_score, f"Fluff {audit.fluff_ratio*100:.1f}%"),
            ("Rhythm", audit.rhythm_score, f"Burst {audit.burstiness:.2f}"),
            ("Energy", audit.energy_score, f"CTA {audit.cta_score}/100"),
        ]
        cards = []
        for title, val, sub in metrics:
            tone = score_color(val)
            cards.append(
                styled_card(
                    padding=12,
                    col={"xs": 6, "sm": 6, "md": 3},
                    content=ft.Column(
                        [
                            ft.Text(title, size=11, color=Palette.MUTED, weight=ft.FontWeight.W_600),
                            ft.Text(f"{val}", size=22, weight=ft.FontWeight.BOLD, color=tone),
                            ft.ProgressBar(
                                value=val / 100.0,
                                color=tone,
                                bgcolor=Palette.SURFACE_ALT,
                                bar_height=4,
                            ),
                            ft.Text(sub, size=11, color=Palette.SUBTLE),
                        ],
                        spacing=4,
                    ),
                )
            )
        return ft.ResponsiveRow(cards, spacing=10, run_spacing=10)

    def _build_beat_timeline(self, beats: list[SentenceBeat]) -> ft.Container:
        pro = self.store.is_pro()
        visible_beats = beats if pro else beats[:3]
        rows: list[ft.Control] = [
            ft.Row(
                [
                    ft.Text("Beat-by-Beat Retention & Energy Arc", size=14, weight=ft.FontWeight.BOLD),
                    pill_badge(
                        "FULL ARC" if pro else "PREVIEW (3 BEATS)",
                        Palette.SURFACE_ALT,
                        Palette.CYAN if pro else Palette.AMBER,
                    ),
                ],
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            )
        ]

        if not visible_beats:
            rows.append(ft.Text("Run an audit to inspect sentence-level pacing.", size=12, color=Palette.MUTED))
        else:
            for beat in visible_beats:
                flag_color = (
                    Palette.ROSE
                    if beat.risk_flag == "weak_open"
                    else Palette.AMBER
                    if beat.risk_flag in ("slow", "flat")
                    else Palette.EMERALD
                )
                flag_label = {
                    "weak_open": "WEAK OPEN",
                    "slow": "SLOW / LONG",
                    "flat": "FLAT ENERGY",
                }.get(beat.risk_flag, "STRONG")

                rows.append(
                    ft.Container(
                        padding=ft.Padding.all(10),
                        bgcolor=Palette.SURFACE_ALT,
                        border_radius=ft.BorderRadius.all(10),
                        border=ft.Border.all(1, Palette.BORDER),
                        content=ft.Column(
                            [
                                ft.Row(
                                    [
                                        ft.Text(
                                            f"Beat {beat.index} · @{beat.cumulative_sec:.1f}s ({beat.duration_sec:.1f}s)",
                                            size=11,
                                            weight=ft.FontWeight.W_600,
                                            color=Palette.CYAN,
                                        ),
                                        pill_badge(flag_label, Palette.CARD, flag_color),
                                    ],
                                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                                ),
                                ft.Text(beat.text, size=12, color=Palette.TEXT),
                                ft.Row(
                                    [
                                        ft.Text(f"Energy {beat.arousal:.0f}%", size=11, color=Palette.MUTED),
                                        ft.Container(
                                            expand=True,
                                            content=ft.ProgressBar(
                                                value=beat.arousal / 100.0,
                                                color=flag_color,
                                                bgcolor=Palette.CARD,
                                                bar_height=5,
                                            ),
                                        ),
                                    ],
                                    spacing=10,
                                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                                ),
                            ],
                            spacing=6,
                        ),
                    )
                )

        if not pro and len(beats) > 3:
            rows.append(
                ft.OutlinedButton(
                    content=f"Unlock all {len(beats)} beats in Pro",
                    icon=ft.Icons.LOCK_OPEN,
                    on_click=lambda _: self._show_paywall_dialog(
                        "Inspect every sentence beat and drop-off risk zone with Pro."
                    ),
                )
            )
        return styled_card(content=ft.Column(rows, spacing=10))

    def _build_diagnostics_panel(self, diagnostics: list[Diagnostic]) -> ft.Container:
        items: list[ft.Control] = [
            ft.Text("Prioritized Diagnostics & Fixes", size=14, weight=ft.FontWeight.BOLD),
        ]
        if not diagnostics:
            items.append(
                ft.Text(
                    "Clean draft! No critical retention killers detected.",
                    size=12,
                    color=Palette.EMERALD,
                )
            )
        else:
            for diag in diagnostics:
                tone = (
                    Palette.ROSE
                    if diag.severity == "critical"
                    else Palette.AMBER
                    if diag.severity == "warning"
                    else Palette.EMERALD
                )
                gain_txt = f" (+{diag.estimated_gain} pts)" if diag.estimated_gain > 0 else ""
                items.append(
                    ft.Container(
                        padding=ft.Padding.all(12),
                        bgcolor=Palette.SURFACE_ALT,
                        border_radius=ft.BorderRadius.all(10),
                        border=ft.Border.only(left=ft.BorderSide(3, tone)),
                        content=ft.Column(
                            [
                                ft.Row(
                                    [
                                        ft.Text(
                                            f"[{diag.category}] {diag.title}{gain_txt}",
                                            size=13,
                                            weight=ft.FontWeight.W_600,
                                            color=tone,
                                            expand=True,
                                        ),
                                    ]
                                ),
                                ft.Text(diag.detail, size=12, color=Palette.MUTED),
                                ft.Text(f"Fix: {diag.fix}", size=12, color=Palette.TEXT),
                            ],
                            spacing=4,
                        ),
                    )
                )
        return styled_card(content=ft.Column(items, spacing=10))

    def _build_studio_view(self) -> ft.Control:
        editor_card = styled_card(
            col={"xs": 12, "md": 6, "lg": 5},
            content=ft.Column(
                [
                    ft.Row(
                        [
                            ft.Text("1. Channel & Script", size=15, weight=ft.FontWeight.BOLD),
                            ft.Row(
                                [
                                    ft.TextButton(
                                        content="Load Weak Draft",
                                        on_click=lambda _: self._load_sample("weak"),
                                    ),
                                    ft.TextButton(
                                        content="Load Viral Hook",
                                        on_click=lambda _: self._load_sample("viral"),
                                    ),
                                ],
                                spacing=4,
                            ),
                        ],
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        wrap=True,
                    ),
                    self._build_platform_chips(),
                    ft.Text(
                        PLATFORMS[self.selected_platform].description,
                        size=12,
                        color=Palette.MUTED,
                    ),
                    self.script_field,
                    ft.Row(
                        [
                            self.live_counter_text,
                        ],
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    ),
                    ft.Row(
                        [
                            ft.FilledButton(
                                content="Analyze Retention",
                                icon=ft.Icons.ANALYTICS,
                                bgcolor=Palette.PRIMARY,
                                color=Palette.TEXT,
                                on_click=self._run_audit_click,
                                expand=True,
                            ),
                            ft.OutlinedButton(
                                content="Save",
                                icon=ft.Icons.BOOKMARK_ADD_OUTLINED,
                                on_click=self._open_save_dialog,
                            ),
                        ],
                        spacing=8,
                    ),
                    ft.Row(
                        [
                            ft.OutlinedButton(
                                content="Copy MD Report (Pro)",
                                icon=ft.Icons.CONTENT_COPY,
                                on_click=self._copy_markdown_click,
                                expand=True,
                            ),
                            ft.OutlinedButton(
                                content="Rewriting..." if self.is_rewriting else "AI Rewrite (BYOK · Pro)",
                                icon=ft.Icons.AUTO_FIX_HIGH,
                                disabled=self.is_rewriting,
                                on_click=self._byok_rewrite_click,
                                expand=True,
                            ),
                        ],
                        spacing=8,
                    ),
                ],
                spacing=12,
            ),
        )

        analytics_col = ft.Column(
            col={"xs": 12, "md": 6, "lg": 7},
            spacing=12,
            controls=[
                self._build_score_hero(self.current_audit),
                self._build_subscore_grid(self.current_audit),
                self._build_beat_timeline(self.current_audit.beats),
                self._build_diagnostics_panel(self.current_audit.diagnostics),
            ],
        )

        return ft.ResponsiveRow(
            [editor_card, analytics_col],
            spacing=14,
            run_spacing=14,
        )

    def _build_ab_lab_view(self) -> ft.Control:
        pro = self.store.is_pro()
        controls: list[ft.Control] = [
            styled_card(
                content=ft.Column(
                    [
                        ft.Row(
                            [
                                ft.Column(
                                    [
                                        ft.Text("A/B Hook Variant Lab", size=16, weight=ft.FontWeight.BOLD),
                                        ft.Text(
                                            "Test 2–6 hook variations head-to-head before recording or publishing.",
                                            size=12,
                                            color=Palette.MUTED,
                                        ),
                                    ],
                                    spacing=2,
                                    expand=True,
                                ),
                                pill_badge("PRO", Palette.PRIMARY if pro else Palette.AMBER, Palette.TEXT),
                            ],
                            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        ),
                        ft.Dropdown(
                            label="Target Platform",
                            value=self.ab_platform_id,
                            bgcolor=Palette.SURFACE_ALT,
                            border_color=Palette.BORDER,
                            options=[ft.dropdown.Option(key=p.id, text=p.name) for p in PLATFORMS.values()],
                            on_select=lambda e: setattr(self, "ab_platform_id", e.control.value or "short_form"),
                        ),
                        *self.ab_fields,
                        ft.Row(
                            [
                                ft.OutlinedButton(
                                    content="+ Add Variant",
                                    on_click=self._add_ab_variant,
                                ),
                                ft.OutlinedButton(
                                    content="- Remove",
                                    disabled=len(self.ab_fields) <= 2,
                                    on_click=self._remove_ab_variant,
                                ),
                                ft.FilledButton(
                                    content="Rank Variants",
                                    icon=ft.Icons.LEADERBOARD,
                                    bgcolor=Palette.PRIMARY,
                                    color=Palette.TEXT,
                                    on_click=self._run_ab_compare,
                                    expand=True,
                                ),
                            ],
                            spacing=8,
                            wrap=True,
                        ),
                    ],
                    spacing=12,
                )
            )
        ]

        if not pro:
            controls.append(
                styled_card(
                    border_color=Palette.AMBER,
                    content=ft.Row(
                        [
                            ft.Icon(ft.Icons.LOCK_OUTLINE, color=Palette.AMBER),
                            ft.Column(
                                [
                                    ft.Text("A/B Hook Variant Lab is a Pro feature", weight=ft.FontWeight.BOLD),
                                    ft.Text(
                                        "Compare up to 6 hooks side-by-side with exact point deltas and win reasons.",
                                        size=12,
                                        color=Palette.MUTED,
                                    ),
                                ],
                                spacing=2,
                                expand=True,
                            ),
                            ft.FilledButton(
                                content="Unlock Pro",
                                bgcolor=Palette.PRIMARY,
                                color=Palette.TEXT,
                                on_click=lambda _: self._show_paywall_dialog(
                                    "Rank multiple hook variations side-by-side with HookPulse Pro."
                                ),
                            ),
                        ],
                        spacing=12,
                        wrap=True,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                )
            )
        elif self.ab_result and self.ab_result.ranked:
            for rank_idx, item in enumerate(self.ab_result.ranked, start=1):
                is_winner = rank_idx == 1
                tone = score_color(item.audit.overall_score)
                reason_line = (
                    " · ".join(item.win_reasons)
                    if is_winner and item.win_reasons
                    else f"Hook {item.audit.hook_score} · Clarity {item.audit.clarity_score}"
                )
                controls.append(
                    styled_card(
                        border_color=Palette.EMERALD if is_winner else Palette.BORDER,
                        content=ft.Column(
                            [
                                ft.Row(
                                    [
                                        ft.Row(
                                            [
                                                pill_badge(
                                                    f"#{rank_idx} WINNER (+{item.delta_from_runner_up} pts)"
                                                    if is_winner
                                                    else f"#{rank_idx}",
                                                    Palette.EMERALD if is_winner else Palette.SURFACE_ALT,
                                                    Palette.BG if is_winner else Palette.MUTED,
                                                ),
                                                ft.Text(item.label, weight=ft.FontWeight.BOLD, size=14),
                                            ],
                                            spacing=8,
                                        ),
                                        ft.Text(
                                            f"{item.audit.overall_score}/100 ({item.audit.grade_label})",
                                            size=16,
                                            weight=ft.FontWeight.BOLD,
                                            color=tone,
                                        ),
                                    ],
                                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                                ),
                                ft.Text(item.text, size=13, color=Palette.TEXT),
                                ft.ProgressBar(
                                    value=item.audit.overall_score / 100.0,
                                    color=tone,
                                    bgcolor=Palette.SURFACE_ALT,
                                    bar_height=6,
                                ),
                                ft.Row(
                                    [
                                        ft.Text(reason_line, size=12, color=Palette.CYAN if is_winner else Palette.MUTED, expand=True),
                                        ft.TextButton(
                                            content="Open in Studio",
                                            on_click=lambda _e, txt=item.text: self._send_variant_to_studio(txt),
                                        ),
                                    ],
                                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                                ),
                            ],
                            spacing=8,
                        ),
                    )
                )

        return ft.Column(controls, spacing=14)

    def _build_vault_view(self) -> ft.Control:
        drafts = self.store.list_drafts(
            search=self.vault_search_query,
            platform=self.vault_platform_filter,
        )
        total_saved = self.store.draft_count()
        pro = self.store.is_pro()

        header_card = styled_card(
            content=ft.Column(
                [
                    ft.Row(
                        [
                            ft.Column(
                                [
                                    ft.Text("Local Hook Vault", size=16, weight=ft.FontWeight.BOLD),
                                    ft.Text(
                                        f"{total_saved} saved" + ("" if pro else f" / {FREE_MAX_DRAFTS} Free limit"),
                                        size=12,
                                        color=Palette.MUTED,
                                    ),
                                ],
                                spacing=2,
                            ),
                            ft.OutlinedButton(
                                content="Export JSON (Pro)",
                                icon=ft.Icons.DOWNLOAD,
                                on_click=self._export_vault_click,
                            ),
                        ],
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        wrap=True,
                    ),
                    ft.Row(
                        [self.vault_search_field, self.vault_filter_dropdown],
                        spacing=10,
                        wrap=True,
                    ),
                ],
                spacing=12,
            )
        )

        items: list[ft.Control] = [header_card]
        if not drafts:
            items.append(
                styled_card(
                    content=ft.Text(
                        "No saved drafts match your filter. Analyze a script in Studio and tap 'Save'.",
                        size=13,
                        color=Palette.MUTED,
                    )
                )
            )
        else:
            for d in drafts:
                tone = score_color(d.overall_score)
                p_label = PLATFORMS[d.platform_id].short_label if d.platform_id in PLATFORMS else d.platform_id
                preview = d.content.replace("\n", " ")[:140]
                items.append(
                    styled_card(
                        content=ft.Column(
                            [
                                ft.Row(
                                    [
                                        ft.Text(d.title, size=14, weight=ft.FontWeight.BOLD, expand=True),
                                        pill_badge(p_label, Palette.SURFACE_ALT, Palette.CYAN),
                                        pill_badge(f"{d.overall_score}/100", Palette.SURFACE_ALT, tone),
                                    ],
                                    spacing=8,
                                    wrap=True,
                                ),
                                ft.Text(preview, size=12, color=Palette.MUTED),
                                ft.Row(
                                    [
                                        ft.Text(
                                            f"{d.word_count} words · Hook {d.hook_score}/100 · {d.updated_at}",
                                            size=11,
                                            color=Palette.SUBTLE,
                                            expand=True,
                                        ),
                                        ft.TextButton(
                                            content="Load",
                                            icon=ft.Icons.OPEN_IN_NEW,
                                            on_click=lambda _e, rec=d: self._load_draft_into_studio(rec),
                                        ),
                                        ft.IconButton(
                                            icon=ft.Icons.DELETE_OUTLINE,
                                            icon_color=Palette.ROSE,
                                            tooltip="Delete draft",
                                            on_click=lambda _e, did=d.id: self._delete_draft(did),
                                        ),
                                    ],
                                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                                ),
                            ],
                            spacing=6,
                        )
                    )
                )

        return ft.Column(items, spacing=12)

    def _build_pro_settings_view(self) -> ft.Control:
        pro = self.store.is_pro()
        used_today = self.store.get_today_audit_count()

        plan_card = styled_card(
            border_color=Palette.PRIMARY if pro else Palette.BORDER,
            content=ft.Column(
                [
                    ft.Row(
                        [
                            ft.Column(
                                [
                                    ft.Text("HookPulse Freemium & Pro", size=16, weight=ft.FontWeight.BOLD),
                                    ft.Text(
                                        "Zero-liability solo-developer creator utility · Priced for US / Tier-1 creators",
                                        size=12,
                                        color=Palette.MUTED,
                                    ),
                                ],
                                spacing=2,
                                expand=True,
                            ),
                            pill_badge("PRO" if pro else "FREE", Palette.PRIMARY if pro else Palette.SURFACE_ALT),
                        ]
                    ),
                    ft.ResponsiveRow(
                        [
                            styled_card(
                                col={"xs": 12, "md": 6},
                                bgcolor=Palette.SURFACE_ALT,
                                content=ft.Column(
                                    [
                                        ft.Text("Free Tier ($0)", weight=ft.FontWeight.BOLD, size=14),
                                        ft.Text(f"• {FREE_DAILY_AUDIT_LIMIT} retention audits per day ({used_today} used today)", size=12, color=Palette.MUTED),
                                        ft.Text("• Short-Form Video & X/LinkedIn modes", size=12, color=Palette.MUTED),
                                        ft.Text("• Hook, Clarity, Rhythm & Energy scores", size=12, color=Palette.MUTED),
                                        ft.Text(f"• Up to {FREE_MAX_DRAFTS} saved Vault drafts", size=12, color=Palette.MUTED),
                                    ],
                                    spacing=5,
                                ),
                            ),
                            styled_card(
                                col={"xs": 12, "md": 6},
                                bgcolor=Palette.SURFACE_ALT,
                                border_color=Palette.PRIMARY,
                                content=ft.Column(
                                    [
                                        ft.Text("Pro ($7.99/mo · $49/yr · $79 Lifetime)", weight=ft.FontWeight.BOLD, size=14, color=Palette.CYAN),
                                        ft.Text("• Unlimited audits & unlimited Vault drafts", size=12, color=Palette.TEXT),
                                        ft.Text("• YouTube Intro (0–30s) & Cold Pitch modes", size=12, color=Palette.TEXT),
                                        ft.Text("• A/B Hook Variant Lab (up to 6 variants)", size=12, color=Palette.TEXT),
                                        ft.Text("• Full Beat Arc + Markdown/JSON Export + BYOK AI", size=12, color=Palette.TEXT),
                                    ],
                                    spacing=5,
                                ),
                            ),
                        ],
                        spacing=10,
                        run_spacing=10,
                    ),
                    ft.Divider(color=Palette.BORDER),
                    ft.Row(
                        [
                            ft.Column(
                                [
                                    ft.Text("Local Demo Pro Mode", weight=ft.FontWeight.W_600, size=14),
                                    ft.Text(
                                        "Toggle locally to test Free gating vs. full Pro workflow (no payment charged).",
                                        size=12,
                                        color=Palette.MUTED,
                                    ),
                                ],
                                spacing=2,
                                expand=True,
                            ),
                            ft.Switch(
                                value=pro,
                                active_color=Palette.PRIMARY,
                                on_change=self._toggle_demo_pro,
                            ),
                        ],
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    ),
                ],
                spacing=12,
            ),
        )

        byok_card = styled_card(
            content=ft.Column(
                [
                    ft.Text("Optional BYOK AI Rewrite Endpoint (Pro)", size=15, weight=ft.FontWeight.BOLD),
                    ft.Text(
                        "Connect your own OpenAI, OpenRouter, Groq, or local Ollama server (http://localhost:11434/v1). Core HookPulse scoring always runs 100% offline.",
                        size=12,
                        color=Palette.MUTED,
                    ),
                    self.byok_url_field,
                    self.byok_model_field,
                    self.byok_key_field,
                    ft.FilledButton(
                        content="Save BYOK Config",
                        icon=ft.Icons.SAVE,
                        bgcolor=Palette.PRIMARY,
                        color=Palette.TEXT,
                        on_click=self._save_byok_settings,
                    ),
                ],
                spacing=10,
            )
        )

        return ft.Column([plan_card, byok_card], spacing=14)

    def _build_active_view(self) -> ft.Control:
        if self.active_tab == 0:
            return self._build_studio_view()
        if self.active_tab == 1:
            return self._build_ab_lab_view()
        if self.active_tab == 2:
            return self._build_vault_view()
        return self._build_pro_settings_view()

    # --- Shell Composition (Phone / Tablet / Desktop) ---

    def _render_shell(self) -> None:
        compact = is_compact_width(self.page.width)
        header = self._build_header()
        body = ft.Container(
            content=ft.Column(
                [self._build_active_view()],
                scroll=ft.ScrollMode.AUTO,
                expand=True,
            ),
            padding=ft.Padding.all(14 if compact else 20),
            expand=True,
        )

        self.page.controls.clear()

        if compact:
            self.page.navigation_bar = ft.NavigationBar(
                selected_index=self.active_tab,
                bgcolor=Palette.CARD,
                indicator_color=Palette.PRIMARY,
                on_change=lambda e: self._on_nav_change(int(e.control.selected_index)),
                destinations=[
                    ft.NavigationBarDestination(icon=ft.Icons.EDIT_NOTE, label="Studio"),
                    ft.NavigationBarDestination(icon=ft.Icons.COMPARE_ARROWS, label="A/B Lab"),
                    ft.NavigationBarDestination(icon=ft.Icons.FOLDER_OUTLINED, label="Vault"),
                    ft.NavigationBarDestination(icon=ft.Icons.WORKSPACE_PREMIUM, label="Pro"),
                ],
            )
            self.page.add(
                ft.Column(
                    [header, body],
                    spacing=0,
                    expand=True,
                )
            )
        else:
            self.page.navigation_bar = None
            rail = ft.NavigationRail(
                selected_index=self.active_tab,
                bgcolor=Palette.CARD,
                indicator_color=Palette.PRIMARY,
                label_type=ft.NavigationRailLabelType.ALL,
                min_width=84,
                on_change=lambda e: self._on_nav_change(int(e.control.selected_index)),
                destinations=[
                    ft.NavigationRailDestination(icon=ft.Icons.EDIT_NOTE, label="Studio"),
                    ft.NavigationRailDestination(icon=ft.Icons.COMPARE_ARROWS, label="A/B Lab"),
                    ft.NavigationRailDestination(icon=ft.Icons.FOLDER_OUTLINED, label="Vault"),
                    ft.NavigationRailDestination(icon=ft.Icons.WORKSPACE_PREMIUM, label="Pro"),
                ],
            )
            self.page.add(
                ft.Column(
                    [
                        header,
                        ft.Row(
                            [
                                rail,
                                ft.VerticalDivider(width=1, color=Palette.BORDER),
                                body,
                            ],
                            spacing=0,
                            expand=True,
                        ),
                    ],
                    spacing=0,
                    expand=True,
                )
            )
        self.page.update()


def create_app(page: ft.Page, db_path: Path | str | None = None) -> HookPulseApp:
    """Instantiate HookPulseApp onto a Flet Page."""
    store = HookPulseStore(db_path=db_path) if db_path else HookPulseStore()
    return HookPulseApp(page=page, store=store)
