"""Local SQLite persistence for HookPulse drafts, freemium quotas, and BYOK settings."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path

from hookpulse.engine import AuditResult


FREE_DAILY_AUDIT_LIMIT = 5
FREE_MAX_DRAFTS = 5


@dataclass
class DraftRecord:
    """Saved script draft with latest audit telemetry."""

    id: int
    title: str
    platform_id: str
    content: str
    overall_score: int
    hook_score: int
    word_count: int
    created_at: str
    updated_at: str


@dataclass
class ByokConfig:
    """Optional user-provided OpenAI-compatible or local Ollama endpoint config."""

    base_url: str = "http://localhost:11434/v1"
    model: str = "llama3.2:3b"
    api_key: str = ""


class HookPulseStore:
    """SQLite-backed storage for drafts, daily free-tier limits, and Pro preferences."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        if db_path is None:
            data_dir = Path.home() / ".hookpulse"
            data_dir.mkdir(parents=True, exist_ok=True)
            self.db_path = data_dir / "hookpulse.db"
        else:
            self.db_path = Path(db_path)
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS drafts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    platform_id TEXT NOT NULL,
                    content TEXT NOT NULL,
                    overall_score INTEGER NOT NULL DEFAULT 0,
                    hook_score INTEGER NOT NULL DEFAULT 0,
                    word_count INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS daily_usage (
                    usage_date TEXT PRIMARY KEY,
                    audit_count INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )

    @staticmethod
    def _today_key() -> str:
        return date.today().isoformat()

    @staticmethod
    def _now_iso() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    # --- Settings & Freemium State ---

    def _get_setting(self, key: str, default: str = "") -> str:
        with self._connect() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
            return str(row["value"]) if row else default

    def _set_setting(self, key: str, value: str) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO settings (key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (key, value),
            )

    def is_pro(self) -> bool:
        return self._get_setting("demo_pro_enabled", "0") == "1"

    def set_pro(self, enabled: bool) -> None:
        self._set_setting("demo_pro_enabled", "1" if enabled else "0")

    def get_byok_config(self) -> ByokConfig:
        return ByokConfig(
            base_url=self._get_setting("byok_base_url", "http://localhost:11434/v1"),
            model=self._get_setting("byok_model", "llama3.2:3b"),
            api_key=self._get_setting("byok_api_key", ""),
        )

    def set_byok_config(self, base_url: str, model: str, api_key: str) -> None:
        self._set_setting("byok_base_url", base_url.strip())
        self._set_setting("byok_model", model.strip())
        self._set_setting("byok_api_key", api_key.strip())

    # --- Daily Quota Ledger ---

    def get_today_audit_count(self, usage_date: str | None = None) -> int:
        day = usage_date or self._today_key()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT audit_count FROM daily_usage WHERE usage_date = ?",
                (day,),
            ).fetchone()
            return int(row["audit_count"]) if row else 0

    def increment_audit_count(self, usage_date: str | None = None) -> int:
        day = usage_date or self._today_key()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO daily_usage (usage_date, audit_count) VALUES (?, 1)
                ON CONFLICT(usage_date) DO UPDATE SET audit_count = audit_count + 1
                """,
                (day,),
            )
        return self.get_today_audit_count(day)

    def can_run_audit(self, usage_date: str | None = None) -> tuple[bool, int]:
        """Return (allowed, remaining_free_audits)."""
        if self.is_pro():
            return True, 999
        used = self.get_today_audit_count(usage_date)
        remaining = max(0, FREE_DAILY_AUDIT_LIMIT - used)
        return remaining > 0, remaining

    def draft_count(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM drafts").fetchone()
            return int(row["cnt"]) if row else 0

    def can_save_draft(self) -> bool:
        if self.is_pro():
            return True
        return self.draft_count() < FREE_MAX_DRAFTS

    # --- Vault Draft CRUD ---

    def save_draft(
        self,
        title: str,
        platform_id: str,
        content: str,
        overall_score: int,
        hook_score: int,
        word_count: int,
        draft_id: int | None = None,
    ) -> int:
        now = self._now_iso()
        clean_title = title.strip() or "Untitled Hook Draft"
        with self._connect() as conn:
            if draft_id is not None:
                cur = conn.execute(
                    """
                    UPDATE drafts
                    SET title = ?, platform_id = ?, content = ?,
                        overall_score = ?, hook_score = ?, word_count = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        clean_title,
                        platform_id,
                        content,
                        overall_score,
                        hook_score,
                        word_count,
                        now,
                        draft_id,
                    ),
                )
                if cur.rowcount > 0:
                    return draft_id
            cur = conn.execute(
                """
                INSERT INTO drafts (
                    title, platform_id, content, overall_score, hook_score, word_count, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    clean_title,
                    platform_id,
                    content,
                    overall_score,
                    hook_score,
                    word_count,
                    now,
                    now,
                ),
            )
            return int(cur.lastrowid)

    def list_drafts(self, search: str = "", platform: str = "all") -> list[DraftRecord]:
        clauses: list[str] = []
        params: list[str] = []
        if search.strip():
            like = f"%{search.strip()}%"
            clauses.append("(title LIKE ? OR content LIKE ?)")
            params.extend([like, like])
        if platform and platform != "all":
            clauses.append("platform_id = ?")
            params.append(platform)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT * FROM drafts {where_sql} ORDER BY id DESC"
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [
            DraftRecord(
                id=int(r["id"]),
                title=str(r["title"]),
                platform_id=str(r["platform_id"]),
                content=str(r["content"]),
                overall_score=int(r["overall_score"]),
                hook_score=int(r["hook_score"]),
                word_count=int(r["word_count"]),
                created_at=str(r["created_at"]),
                updated_at=str(r["updated_at"]),
            )
            for r in rows
        ]

    def get_draft(self, draft_id: int) -> DraftRecord | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM drafts WHERE id = ?", (draft_id,)).fetchone()
        if not row:
            return None
        return DraftRecord(
            id=int(row["id"]),
            title=str(row["title"]),
            platform_id=str(row["platform_id"]),
            content=str(row["content"]),
            overall_score=int(row["overall_score"]),
            hook_score=int(row["hook_score"]),
            word_count=int(row["word_count"]),
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
        )

    def delete_draft(self, draft_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM drafts WHERE id = ?", (draft_id,))
            return cur.rowcount > 0


def export_audit_markdown(audit: AuditResult, title: str = "") -> str:
    """Format an AuditResult as clean Markdown for Notion, GitHub, or client docs."""
    heading = title.strip() or "HookPulse Retention Audit"
    lines = [
        f"# {heading}",
        "",
        f"- **Platform:** {audit.platform_name}",
        f"- **Overall Score:** {audit.overall_score}/100 (Grade **{audit.grade_label}**)",
        f"- **Estimated Duration:** {audit.estimated_seconds:.1f}s ({audit.word_count} words)",
        f"- **Hook Window:** {audit.hook_seconds:.1f}s · **Reading Level:** Grade {audit.reading_grade:.1f}",
        "",
        "## Sub-Scores",
        f"- Hook Strength: **{audit.hook_score}/100**",
        f"- Clarity & Fluff-Free: **{audit.clarity_score}/100**",
        f"- Pacing & Burstiness: **{audit.rhythm_score}/100** (burstiness `{audit.burstiness:.2f}`)",
        f"- Energy & Stakes: **{audit.energy_score}/100**",
        f"- Payoff / CTA: **{audit.cta_score}/100**",
        "",
        "## Prioritized Fixes",
    ]
    if not audit.diagnostics:
        lines.append("- No major retention blockers detected.")
    else:
        for diag in audit.diagnostics:
            gain = f" (+{diag.estimated_gain} pts)" if diag.estimated_gain > 0 else ""
            lines.append(f"- **[{diag.severity.upper()}] {diag.title}{gain}:** {diag.fix}")
    lines.extend(["", "## Beat-by-Beat Timeline"])
    for beat in audit.beats:
        flag = f" `[{beat.risk_flag}]`" if beat.risk_flag else ""
        lines.append(
            f"- **Beat {beat.index}** (@{beat.cumulative_sec:.1f}s, {beat.duration_sec:.1f}s, "
            f"energy {beat.arousal:.0f}%){flag}: {beat.text}"
        )
    return "\n".join(lines)


def export_vault_json(drafts: list[DraftRecord]) -> str:
    """Serialize saved drafts to portable JSON."""
    payload = [
        {
            "id": d.id,
            "title": d.title,
            "platform_id": d.platform_id,
            "content": d.content,
            "overall_score": d.overall_score,
            "hook_score": d.hook_score,
            "word_count": d.word_count,
            "created_at": d.created_at,
            "updated_at": d.updated_at,
        }
        for d in drafts
    ]
    return json.dumps(payload, indent=2)
