"""Unit tests for SQLite Vault storage, freemium limits, and exports."""

import json
from pathlib import Path

from hookpulse.engine import analyze_script
from hookpulse.storage import (
    FREE_DAILY_AUDIT_LIMIT,
    FREE_MAX_DRAFTS,
    HookPulseStore,
    export_audit_markdown,
    export_vault_json,
)


def test_daily_quota_and_pro_bypass(tmp_path: Path) -> None:
    store = HookPulseStore(tmp_path / "test.db")
    assert not store.is_pro()

    for i in range(FREE_DAILY_AUDIT_LIMIT):
        allowed, rem = store.can_run_audit("2026-12-11")
        assert allowed is True
        assert rem == FREE_DAILY_AUDIT_LIMIT - i
        store.increment_audit_count("2026-12-11")

    allowed, rem = store.can_run_audit("2026-12-11")
    assert allowed is False
    assert rem == 0

    # New day resets quota
    allowed_next, rem_next = store.can_run_audit("2026-12-12")
    assert allowed_next is True
    assert rem_next == FREE_DAILY_AUDIT_LIMIT

    # Pro bypasses quota
    store.set_pro(True)
    assert store.is_pro() is True
    allowed_pro, _ = store.can_run_audit("2026-12-11")
    assert allowed_pro is True


def test_draft_crud_search_filter_and_free_cap(tmp_path: Path) -> None:
    store = HookPulseStore(tmp_path / "vault.db")

    ids = []
    for idx in range(FREE_MAX_DRAFTS):
        assert store.can_save_draft() is True
        draft_id = store.save_draft(
            title=f"Hook #{idx}",
            platform_id="short_form" if idx % 2 == 0 else "social_post",
            content=f"80% of viewers miss step {idx}.",
            overall_score=80 + idx,
            hook_score=85,
            word_count=7,
        )
        ids.append(draft_id)

    assert store.can_save_draft() is False
    store.set_pro(True)
    assert store.can_save_draft() is True

    # Update existing draft
    updated_id = store.save_draft(
        title="Hook #0 Updated",
        platform_id="short_form",
        content="Updated content",
        overall_score=91,
        hook_score=92,
        word_count=2,
        draft_id=ids[0],
    )
    assert updated_id == ids[0]
    fetched = store.get_draft(ids[0])
    assert fetched is not None
    assert fetched.title == "Hook #0 Updated"
    assert fetched.overall_score == 91

    # Search & filter
    assert len(store.list_drafts(search="Updated")) == 1
    assert len(store.list_drafts(platform="social_post")) == 2

    # Delete
    assert store.delete_draft(ids[1]) is True
    assert store.get_draft(ids[1]) is None


def test_byok_settings_and_exports(tmp_path: Path) -> None:
    store = HookPulseStore(tmp_path / "settings.db")
    store.set_byok_config("https://api.openai.com/v1", "gpt-4o-mini", "sk-test-123")
    cfg = store.get_byok_config()
    assert cfg.base_url == "https://api.openai.com/v1"
    assert cfg.model == "gpt-4o-mini"
    assert cfg.api_key == "sk-test-123"

    audit = analyze_script("82% of hooks fail in 3 seconds. Cut filler now.", platform_id="short_form")
    md = export_audit_markdown(audit, title="Sample Audit")
    assert "# Sample Audit" in md
    assert "Overall Score:" in md
    assert "Beat-by-Beat Timeline" in md

    store.save_draft("Export Me", "short_form", "Test content", 88, 90, 2)
    raw_json = export_vault_json(store.list_drafts())
    parsed = json.loads(raw_json)
    assert len(parsed) == 1
    assert parsed[0]["title"] == "Export Me"
