# HookPulse — On-Device AI Hook & Retention Studio

**HookPulse** is a cross-platform **Flutter** mobile, tablet, desktop, and web application built in **Pure Python + Flet** (`flet>=1.x`). It runs a zero-dependency, offline NLP & mathematical retention engine directly on the user's device to audit YouTube intros, Reels/TikTok/Shorts hooks, X/LinkedIn posts, and cold pitches before publishing.

---

## Why This Market & Solo-Dev Revenue Model?

- **Real US / Tier-1 Creator Gap:** Millions of US, UK, Canadian, and EU creators, founders, and newsletter writers spend hours recording or posting content that loses 60%+ of its audience in the first 3 seconds due to throat-clearing openers, monotone cadence, passive voice, and filler words. Existing tools either lock basic writing checks behind bloated web dashboards or send unpublished drafts to third-party servers.
- **Zero-Liability Solo Developer Friendly:** HookPulse is a pure creative-writing and pacing analytics utility—no medical, legal, tax, or financial advice, and no corporate entity required to publish on the App Store, Google Play, Gumroad, or LemonSqueezy.
- **Proven Freemium Monetization:**
  - **Free (`$0`):** 5 audits/day, Short-Form Video & X/LinkedIn modes, Hook/Clarity/Rhythm/Energy scoring, 3-beat timeline preview, and up to 5 saved local Vault drafts.
  - **Pro (`$7.99/mo` · `$49/yr` · `$79 Lifetime`):** Unlimited audits & Vault drafts, YouTube Intro (0–30s) & Cold Pitch calibration, **A/B Hook Variant Lab** (rank 2–6 variants head-to-head), full beat-by-beat retention arc, 1-tap Markdown & JSON exports, and optional **BYOK AI Rewrite** (OpenAI, OpenRouter, Groq, or local Ollama).
  - Includes a built-in **Local Demo Pro Mode** toggle in **Pro & Settings** so reviewers and portfolio visitors can test both Free gating and Pro tools immediately.

---

## Architecture & Offline NLP Engine

HookPulse runs 100% locally with sub-millisecond inference and zero external ML runtime bloat (`torch`/`transformers` not required for mobile builds):

1. **Hook Window Analyzer (`src/hookpulse/engine.py`):** Evaluates the channel-calibrated opening window (e.g., first ~18 words / ~3–6s for short-form video), penalizing throat-clearing openers (`"Hey guys"`, `"In today's video"`, `"Hope this finds you well"`) and rewarding curiosity loops (contrast pivots, concrete numbers, 2nd-person framing, and tension questions).
2. **Spoken Pacing & Burstiness:** Computes sentence-level spoken duration at channel-specific WPM (`155–210 WPM`) and **burstiness** (coefficient of variation of sentence lengths) to flag monotone rhythm and >9.5s drop-off danger beats.
3. **Clarity, Fluff & Readability:** Implements Flesch-Kincaid Grade Level, Flesch Reading Ease, passive-voice regex detection (with adjective exclusions), filler/hedging density, and Guiraud's length-normalized lexical diversity.
4. **Local SQLite Vault & Quota Ledger (`src/hookpulse/storage.py`):** Persists drafts, daily free-tier audit counters, and BYOK config locally using parameterized SQLite queries.
5. **Responsive Flutter UI (`src/hookpulse/ui.py`):** Adapts automatically across phones (`<720px` bottom `NavigationBar`), tablets, foldables, desktops, and web (`>=720px` left `NavigationRail` + two-column `ResponsiveRow`).

---

## Quickstart (macOS Apple Silicon / Linux / Windows)

```bash
cd hookpulse
uv sync
uv run pytest -v
```

### Run Locally (Native Desktop Window or Browser)

```bash
# Native Flutter desktop window (macOS / Windows / Linux)
uv run flet run src/main.py

# Or run in web browser
uv run flet run --web src/main.py
```

---

## Building Native iOS & Android Apps

Flet compiles this Python codebase into real native Flutter binaries:

```bash
# Android APK / Play Store App Bundle
uv run flet build apk
uv run flet build aab

# iOS IPA (requires Xcode + Apple Developer account on macOS)
uv run flet build ipa

# macOS App / Web Static Bundle
uv run flet build macos
uv run flet build web
```

*(Note: Production App Store / Play Store billing integrates via `RevenueCat` / native StoreKit & Google Play Billing plugins on top of `HookPulseStore.is_pro()`.)*
