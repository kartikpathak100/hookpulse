"""Offline Python NLP/ML engine for hook strength, pacing, clarity, and retention scoring."""

from __future__ import annotations

import json
import math
import re
import statistics
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class PlatformProfile:
    """Calibrated audience attention and pacing targets for a distribution channel."""

    id: str
    name: str
    short_label: str
    wpm: int
    hook_word_limit: int
    optimal_hook_words: int
    target_grade_min: float
    target_grade_max: float
    ideal_min_words: int
    ideal_max_words: int
    pro_only: bool = False
    description: str = ""


PLATFORMS: dict[str, PlatformProfile] = {
    "short_form": PlatformProfile(
        id="short_form",
        name="Short-Form Video Hook (Reels / TikTok / Shorts)",
        short_label="Short Video",
        wpm=160,
        hook_word_limit=18,
        optimal_hook_words=9,
        target_grade_min=4.0,
        target_grade_max=7.0,
        ideal_min_words=35,
        ideal_max_words=160,
        pro_only=False,
        description="First 3 seconds (~8 words) must open a curiosity loop before scroll-away.",
    ),
    "social_post": PlatformProfile(
        id="social_post",
        name="X / LinkedIn Post",
        short_label="X / LinkedIn",
        wpm=200,
        hook_word_limit=22,
        optimal_hook_words=12,
        target_grade_min=5.0,
        target_grade_max=8.5,
        ideal_min_words=30,
        ideal_max_words=220,
        pro_only=False,
        description="First 2 lines above the fold must earn the 'See more' click.",
    ),
    "youtube_intro": PlatformProfile(
        id="youtube_intro",
        name="YouTube Intro (0–30s)",
        short_label="YT Intro",
        wpm=155,
        hook_word_limit=25,
        optimal_hook_words=14,
        target_grade_min=5.0,
        target_grade_max=8.0,
        ideal_min_words=55,
        ideal_max_words=110,
        pro_only=True,
        description="Confirm the click promise fast, raise stakes, and transition without fluff.",
    ),
    "cold_pitch": PlatformProfile(
        id="cold_pitch",
        name="Cold Pitch / Newsletter Opener",
        short_label="Cold Pitch",
        wpm=210,
        hook_word_limit=20,
        optimal_hook_words=11,
        target_grade_min=5.5,
        target_grade_max=9.0,
        ideal_min_words=40,
        ideal_max_words=150,
        pro_only=True,
        description="Lead with recipient pain/outcome, zero pleasantries, crisp single CTA.",
    ),
}


@dataclass
class SentenceBeat:
    """Retention & pacing telemetry for a single sentence beat."""

    index: int
    text: str
    word_count: int
    duration_sec: float
    cumulative_sec: float
    arousal: float
    polarity: float
    risk_flag: str = ""  # "", "slow", "flat", "weak_open"


@dataclass
class Diagnostic:
    """Actionable finding with severity, excerpt, and expected point lift."""

    severity: str  # "critical", "warning", "win"
    category: str
    title: str
    detail: str
    fix: str
    excerpt: str = ""
    estimated_gain: int = 0


@dataclass
class AuditResult:
    """Full retention and hook analysis output."""

    platform_id: str
    platform_name: str
    overall_score: int
    grade_label: str
    hook_score: int
    clarity_score: int
    rhythm_score: int
    energy_score: int
    cta_score: int
    word_count: int
    sentence_count: int
    estimated_seconds: float
    hook_seconds: float
    reading_grade: float
    reading_ease: float
    burstiness: float
    fluff_ratio: float
    passive_count: int
    lexical_diversity: float
    beats: list[SentenceBeat] = field(default_factory=list)
    diagnostics: list[Diagnostic] = field(default_factory=list)


@dataclass
class VariantComparisonItem:
    """Single ranked entry in an A/B hook comparison."""

    label: str
    text: str
    audit: AuditResult
    delta_from_runner_up: int = 0
    win_reasons: list[str] = field(default_factory=list)


@dataclass
class ComparisonResult:
    """Ranked A/B comparison across 2–6 hook variants."""

    platform_id: str
    ranked: list[VariantComparisonItem]
    winner: VariantComparisonItem | None


_WORD_RE = re.compile(r"[A-Za-z0-9]+(?:['’-][A-Za-z0-9]+)*")
_NUMBER_RE = re.compile(r"(?:\$|€|£)?\b\d+(?:[.,]\d+)?%?(?:x|k|m|b|s|sec|min|hr|hrs|days?)?\b", re.I)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")

_WEAK_OPENERS: tuple[tuple[str, str], ...] = (
    ("hey guys", "Avoid generic greetings like 'Hey guys' — start mid-tension."),
    ("hi everyone", "Drop 'Hi everyone' and open with the outcome or conflict."),
    ("welcome back", "Skip 'Welcome back' in the hook; earn retention first."),
    ("in today's video", "Never say 'In today's video'; jump straight into the stakes."),
    ("in this video", "Replace 'In this video' with a concrete promise or contrast."),
    ("hope this finds you well", "Delete 'Hope this finds you well'; it signals cold spam."),
    ("i just wanted to", "Remove apologetic phrasing ('I just wanted to')."),
    ("so today we are going to", "Cut meta-narration ('So today we are going to')."),
    ("let me explain", "Don't announce an explanation—deliver the hook tension first."),
    ("a lot of people ask me", "Replace 'A lot of people ask me' with the raw question or mistake."),
)

_CONTRAST_PIVOTS = {
    "but",
    "yet",
    "except",
    "instead",
    "however",
    "until",
    "without",
    "never",
    "stop",
    "unless",
    "actually",
    "wrong",
    "truth",
    "secret",
    "mistake",
    "hidden",
    "nobody",
}

_SECOND_PERSON = {"you", "your", "you're", "you'll", "you've", "yours", "yourself"}

_FILLER_WORDS = {
    "basically",
    "literally",
    "very",
    "really",
    "just",
    "honestly",
    "maybe",
    "perhaps",
    "actually",
    "definitely",
    "totally",
    "extremely",
    "simply",
    "quite",
    "somewhat",
    "obviously",
}

_FILLER_PHRASES = (
    "kind of",
    "sort of",
    "in order to",
    "at the end of the day",
    "needless to say",
    "the fact that",
    "as a matter of fact",
)

_PASSIVE_RE = re.compile(
    r"\b(am|is|are|was|were|be|been|being)\s+([a-z]+(?:ed|en|wn|ht|lt))\b",
    re.I,
)
_PASSIVE_ADJECTIVE_EXCLUSIONS = {
    "excited",
    "interested",
    "tired",
    "bored",
    "worried",
    "surprised",
    "confused",
    "scared",
    "married",
    "located",
    "based",
    "open",
    "broken",
    "closed",
}

_POWER_POSITIVE = {
    "proven",
    "instant",
    "fastest",
    "double",
    "triple",
    "unlock",
    "save",
    "boost",
    "exact",
    "free",
    "guaranteed",
    "effortless",
    "winning",
    "viral",
    "secret",
    "insane",
    "breakthrough",
    "clear",
    "simple",
    "sharp",
    "revenue",
    "growth",
    "profit",
    "scale",
    "master",
    "build",
    "ship",
    "launch",
}

_URGENCY_PAIN = {
    "stop",
    "mistake",
    "losing",
    "waste",
    "wasting",
    "broken",
    "fail",
    "failed",
    "failing",
    "kill",
    "killing",
    "trap",
    "dead",
    "worst",
    "never",
    "bleeding",
    "burn",
    "cost",
    "risk",
    "warning",
    "avoid",
    "invisible",
    "silent",
    "overlooked",
    "wrong",
    "stuck",
    "late",
}

_CTA_MARKERS = {
    "comment",
    "reply",
    "follow",
    "subscribe",
    "save",
    "share",
    "bookmark",
    "link",
    "download",
    "try",
    "grab",
    "click",
    "dm",
    "send",
    "join",
    "watch",
    "start",
    "steal",
    "use",
    "test",
    "check",
    "open",
    "book",
    "let me know",
}


SAMPLE_SCRIPTS: dict[str, dict[str, str]] = {
    "weak": {
        "title": "Weak Draft (Throat-Clearing & Fluff)",
        "platform_id": "short_form",
        "text": (
            "Hey guys, welcome back to my channel! In today's video I just wanted to "
            "basically talk about something that a lot of people ask me about, which is "
            "how to actually write better hooks for your videos.\n"
            "Honestly, writing hooks is very important because if your hook is not really "
            "good, people might sort of scroll away and your retention will be lowered by "
            "the algorithm.\n"
            "So today we are going to go over a few general tips that were tested by "
            "various creators over time to maybe improve things."
        ),
    },
    "viral": {
        "title": "High-Retention Viral Hook",
        "platform_id": "short_form",
        "text": (
            "82% of viewers scroll past your video in 3 seconds—not because your edit is bad, "
            "but because your first sentence is polite.\n"
            "Stop saying 'Hey guys.' Open with the exact mistake costing them time or money.\n"
            "Watch what happens when you cut 12 filler words and lead with a specific number: "
            "curiosity spikes, pacing snaps, and watch-time doubles.\n"
            "Save this 3-part hook formula and test it on your next upload tonight."
        ),
    },
}


def tokenize_words(text: str) -> list[str]:
    """Extract word tokens from text."""
    return _WORD_RE.findall(text)


def split_sentences(text: str) -> list[str]:
    """Split script into clean, non-empty sentence or line beats."""
    stripped = text.strip()
    if not stripped:
        return []
    raw_parts = _SENTENCE_SPLIT_RE.split(stripped)
    beats = [part.strip() for part in raw_parts if part and part.strip()]
    return beats if beats else [stripped]


def count_syllables(word: str) -> int:
    """Estimate English syllable count for readability calculations."""
    clean = re.sub(r"[^a-z]", "", word.lower())
    if not clean:
        return 1
    if len(clean) <= 3:
        return 1
    clean = re.sub(r"(?:[^laeiouy]es|ed|[^laeiouy]e)$", "", clean)
    clean = re.sub(r"^y", "", clean)
    vowels = re.findall(r"[aeiouy]{1,2}", clean)
    return max(1, len(vowels))


def flesch_metrics(text: str) -> tuple[float, float]:
    """Return (flesch_kincaid_grade, flesch_reading_ease)."""
    words = tokenize_words(text)
    sentences = split_sentences(text)
    if not words or not sentences:
        return 0.0, 100.0
    total_words = len(words)
    total_sentences = max(1, len(sentences))
    total_syllables = sum(count_syllables(w) for w in words)
    wps = total_words / total_sentences
    spw = total_syllables / total_words
    fk_grade = max(0.0, 0.39 * wps + 11.8 * spw - 15.59)
    ease = max(0.0, min(100.0, 206.835 - 1.015 * wps - 84.6 * spw))
    return round(fk_grade, 1), round(ease, 1)


def _clamp(value: float, low: float = 0.0, high: float = 100.0) -> int:
    return int(round(max(low, min(high, value))))


def _grade_from_score(score: int) -> str:
    if score >= 90:
        return "S"
    if score >= 80:
        return "A"
    if score >= 68:
        return "B"
    if score >= 52:
        return "C"
    return "D"


def _detect_passive_voice(text: str) -> list[str]:
    matches: list[str] = []
    for match in _PASSIVE_RE.finditer(text):
        participle = match.group(2).lower()
        if participle not in _PASSIVE_ADJECTIVE_EXCLUSIONS:
            matches.append(match.group(0))
    return matches


def _count_fluff(text: str, words_lower: list[str]) -> tuple[int, list[str]]:
    found: list[str] = []
    lower_text = text.lower()
    for phrase in _FILLER_PHRASES:
        occurrences = len(re.findall(r"\b" + re.escape(phrase) + r"\b", lower_text))
        if occurrences:
            found.extend([phrase] * occurrences)
    for w in words_lower:
        if w in _FILLER_WORDS:
            found.append(w)
    return len(found), found


def analyze_script(text: str, platform_id: str = "short_form") -> AuditResult:
    """Run full offline NLP hook, clarity, rhythm, energy, and retention audit."""
    profile = PLATFORMS.get(platform_id, PLATFORMS["short_form"])
    clean_text = text.strip()
    if not clean_text:
        return AuditResult(
            platform_id=profile.id,
            platform_name=profile.name,
            overall_score=0,
            grade_label="D",
            hook_score=0,
            clarity_score=0,
            rhythm_score=0,
            energy_score=0,
            cta_score=0,
            word_count=0,
            sentence_count=0,
            estimated_seconds=0.0,
            hook_seconds=0.0,
            reading_grade=0.0,
            reading_ease=100.0,
            burstiness=0.0,
            fluff_ratio=0.0,
            passive_count=0,
            lexical_diversity=0.0,
            beats=[],
            diagnostics=[
                Diagnostic(
                    severity="critical",
                    category="Input",
                    title="Paste a script or hook to audit",
                    detail="No words detected yet.",
                    fix="Enter at least one sentence or tap 'Load Weak Draft' / 'Load Viral Hook'.",
                    estimated_gain=0,
                )
            ],
        )

    words = tokenize_words(clean_text)
    words_lower = [w.lower() for w in words]
    word_count = len(words)
    sentences = split_sentences(clean_text)
    sentence_count = len(sentences)

    if word_count == 0:
        return analyze_script("", platform_id=profile.id)

    fk_grade, reading_ease = flesch_metrics(clean_text)
    estimated_seconds = round((word_count / profile.wpm) * 60.0, 1)

    # --- 1. Beat-by-Beat Pacing & Tension Arc ---
    beats: list[SentenceBeat] = []
    sentence_lengths: list[int] = []
    cumulative_words = 0
    for idx, sent in enumerate(sentences, start=1):
        s_words = tokenize_words(sent)
        s_lower = [w.lower() for w in s_words]
        s_count = max(1, len(s_words))
        sentence_lengths.append(s_count)
        dur = round((s_count / profile.wpm) * 60.0, 1)
        cumulative_words += s_count
        cumulative_sec = round((cumulative_words / profile.wpm) * 60.0, 1)

        pos_hits = sum(1 for w in s_lower if w in _POWER_POSITIVE)
        pain_hits = sum(1 for w in s_lower if w in _URGENCY_PAIN)
        has_num = 1 if _NUMBER_RE.search(sent) else 0
        has_punct_energy = 1 if ("?" in sent or "!" in sent or "—" in sent) else 0
        has_you = 1 if any(w in _SECOND_PERSON for w in s_lower) else 0

        arousal_raw = (
            25.0
            + min(30.0, (pos_hits + pain_hits) * 14.0)
            + has_num * 16.0
            + has_punct_energy * 12.0
            + has_you * 10.0
        )
        if s_count > 26:
            arousal_raw -= 14.0
        arousal = round(max(10.0, min(100.0, arousal_raw)), 1)
        polarity = round((pos_hits - pain_hits * 0.7) / max(1, s_count) * 10.0, 2)

        flag = ""
        sent_l = sent.lower()
        if idx == 1 and any(phrase in sent_l for phrase, _ in _WEAK_OPENERS):
            flag = "weak_open"
        elif dur > 9.5 or s_count > 28:
            flag = "slow"
        elif arousal < 32.0:
            flag = "flat"

        beats.append(
            SentenceBeat(
                index=idx,
                text=sent,
                word_count=s_count,
                duration_sec=dur,
                cumulative_sec=cumulative_sec,
                arousal=arousal,
                polarity=polarity,
                risk_flag=flag,
            )
        )

    # --- 2. Hook Window Analysis ---
    first_sentence = sentences[0]
    hook_words = tokenize_words(first_sentence)
    hook_word_len = len(hook_words)
    hook_seconds = round((hook_word_len / profile.wpm) * 60.0, 1)

    opening_slice_text = " ".join(words[: max(profile.hook_word_limit, hook_word_len)]).lower()
    hook_l = first_sentence.lower()

    hook_points = 46.0
    diagnostics: list[Diagnostic] = []

    weak_opener_hits = [(p, msg) for p, msg in _WEAK_OPENERS if p in opening_slice_text]
    if weak_opener_hits:
        penalty = min(32.0, 22.0 + (len(weak_opener_hits) - 1) * 8.0)
        hook_points -= penalty
        phrase, advice = weak_opener_hits[0]
        diagnostics.append(
            Diagnostic(
                severity="critical",
                category="Hook",
                title=f"Weak throat-clearing opener ('{phrase}')",
                detail="Viewers decide in ~3 seconds. Greeting or meta-intro phrases spike immediate drop-off.",
                fix=advice,
                excerpt=first_sentence[:110],
                estimated_gain=int(penalty * 0.6),
            )
        )

    if hook_word_len <= profile.optimal_hook_words + 4:
        hook_points += 14.0
    elif hook_word_len <= profile.hook_word_limit:
        hook_points += 7.0
    else:
        over = hook_word_len - profile.hook_word_limit
        pen = min(20.0, over * 1.2)
        hook_points -= pen
        diagnostics.append(
            Diagnostic(
                severity="warning",
                category="Hook",
                title=f"Opening line takes {hook_seconds:.1f}s ({hook_word_len} words)",
                detail=f"Target hook window for {profile.short_label} is ≤{profile.hook_word_limit} words.",
                fix="Split the first sentence at the pivot or trim setup words before the tension.",
                excerpt=first_sentence[:110],
                estimated_gain=9,
            )
        )

    has_hook_number = bool(_NUMBER_RE.search(first_sentence))
    has_hook_you = any(w.lower() in _SECOND_PERSON for w in hook_words)
    has_hook_contrast = any(w.lower() in _CONTRAST_PIVOTS for w in hook_words) or ("—" in first_sentence)
    has_hook_question = "?" in first_sentence
    has_hook_pain_or_power = any(
        w.lower() in (_URGENCY_PAIN | _POWER_POSITIVE) for w in hook_words
    )

    if has_hook_number:
        hook_points += 12.0
    if has_hook_you:
        hook_points += 10.0
    if has_hook_contrast:
        hook_points += 12.0
    if has_hook_question:
        hook_points += 8.0
    if has_hook_pain_or_power:
        hook_points += 10.0

    if not (has_hook_number or has_hook_contrast or has_hook_question):
        diagnostics.append(
            Diagnostic(
                severity="warning",
                category="Curiosity Gap",
                title="Opening lacks a concrete number, contrast, or tension question",
                detail="Without a specific metric or pattern interrupt, the first line feels predictable.",
                fix="Add a specific number ('82%', '3 steps', '$400') or a contrast pivot ('not X, but Y').",
                excerpt=first_sentence[:110],
                estimated_gain=11,
            )
        )
    elif not weak_opener_hits and (has_hook_number or has_hook_contrast):
        diagnostics.append(
            Diagnostic(
                severity="win",
                category="Hook",
                title="Strong curiosity loop in opening beat",
                detail="Your hook combines specificity and tension without throat-clearing.",
                fix="Keep this opener intact when editing downstream lines.",
                excerpt=first_sentence[:110],
                estimated_gain=0,
            )
        )

    hook_score = _clamp(hook_points)

    # --- 3. Clarity & Fluff Analysis ---
    fluff_count, fluff_list = _count_fluff(clean_text, words_lower)
    fluff_ratio = round(fluff_count / word_count, 4)
    passive_hits = _detect_passive_voice(clean_text)
    passive_count = len(passive_hits)

    unique_words = len(set(words_lower))
    guiraud_r = round(unique_words / math.sqrt(word_count), 2)

    clarity_points = 92.0
    clarity_points -= min(38.0, fluff_ratio * 420.0)
    clarity_points -= min(20.0, passive_count * 7.5)

    if fk_grade > profile.target_grade_max:
        grade_over = fk_grade - profile.target_grade_max
        clarity_points -= min(22.0, grade_over * 4.5)
        diagnostics.append(
            Diagnostic(
                severity="warning",
                category="Readability",
                title=f"Reading level is Grade {fk_grade:.1f} (target ≤{profile.target_grade_max:.0f})",
                detail="Dense multi-syllable phrasing slows spoken comprehension on mobile.",
                fix="Swap 3-syllable words for punchy everyday verbs and shorter clauses.",
                estimated_gain=8,
            )
        )

    if fluff_count >= 2:
        unique_fluff = list(dict.fromkeys(fluff_list))[:5]
        diagnostics.append(
            Diagnostic(
                severity="critical" if fluff_ratio >= 0.04 else "warning",
                category="Fluff",
                title=f"Detected {fluff_count} filler/hedging terms ({fluff_ratio*100:.1f}%)",
                detail=f"Found: {', '.join(unique_fluff)}. Hedging erodes authority and burns hook seconds.",
                fix="Delete 'just / really / basically / sort of / maybe' and state the claim directly.",
                estimated_gain=10,
            )
        )

    if passive_count >= 1:
        diagnostics.append(
            Diagnostic(
                severity="warning",
                category="Active Voice",
                title=f"{passive_count} passive-voice construction(s) detected",
                detail=f"Example: '{passive_hits[0]}'. Passive verbs soften urgency.",
                fix="Flip subject and actor so the subject performs an active verb.",
                excerpt=passive_hits[0],
                estimated_gain=6,
            )
        )

    clarity_score = _clamp(clarity_points)

    # --- 4. Rhythm & Burstiness Analysis ---
    if len(sentence_lengths) >= 3:
        mean_len = statistics.mean(sentence_lengths)
        stdev_len = statistics.pstdev(sentence_lengths)
        burstiness = round(stdev_len / max(1.0, mean_len), 2)
    elif len(sentence_lengths) == 2:
        diff = abs(sentence_lengths[0] - sentence_lengths[1])
        burstiness = round(diff / max(1.0, sum(sentence_lengths) / 2), 2)
    else:
        burstiness = 0.0

    rhythm_points = 72.0
    if sentence_count >= 2:
        if 0.25 <= burstiness <= 0.75:
            rhythm_points += 20.0
        elif burstiness < 0.18:
            rhythm_points -= 16.0
            diagnostics.append(
                Diagnostic(
                    severity="warning",
                    category="Pacing",
                    title="Monotone sentence cadence",
                    detail=f"Burstiness is {burstiness:.2f}. Uniform sentence lengths lull attention.",
                    fix="Follow a long setup sentence with a crisp 3–6 word punchline.",
                    estimated_gain=8,
                )
            )
        else:
            rhythm_points += 8.0
    else:
        rhythm_points -= 12.0 if word_count > 22 else 0.0

    slow_beats = [b for b in beats if b.risk_flag == "slow"]
    if slow_beats:
        rhythm_points -= min(24.0, len(slow_beats) * 10.0)
        diagnostics.append(
            Diagnostic(
                severity="warning",
                category="Drop-Off Risk",
                title=f"Beat #{slow_beats[0].index} runs {slow_beats[0].duration_sec:.1f}s without a breath",
                detail="Single sentences exceeding ~9.5s risk viewer zone-out.",
                fix="Break long sentences into two beats with a pattern interrupt or period.",
                excerpt=slow_beats[0].text[:110],
                estimated_gain=7,
            )
        )

    if word_count < 15:
        rhythm_points -= 10.0
    elif word_count > profile.ideal_max_words * 1.4:
        rhythm_points -= 10.0

    rhythm_score = _clamp(rhythm_points)

    # --- 5. Energy & Retention Arc ---
    avg_arousal = statistics.mean(b.arousal for b in beats) if beats else 0.0
    you_count = sum(1 for w in words_lower if w in _SECOND_PERSON)
    you_density = you_count / word_count
    power_or_pain = sum(1 for w in words_lower if w in (_POWER_POSITIVE | _URGENCY_PAIN))

    energy_points = avg_arousal * 0.75 + min(18.0, you_density * 260.0) + min(14.0, power_or_pain * 3.5)
    if you_count == 0 and word_count >= 20:
        energy_points -= 10.0
        diagnostics.append(
            Diagnostic(
                severity="warning",
                category="Audience Focus",
                title="Zero direct 2nd-person ('you / your') framing",
                detail="Scripts that never address 'you' feel like a lecture instead of personal value.",
                fix="Reframe at least two lines around what the viewer gains or avoids.",
                estimated_gain=6,
            )
        )
    energy_score = _clamp(energy_points)

    # --- 6. CTA / Payoff Closure ---
    last_sentence_l = sentences[-1].lower()
    has_cta = any(marker in last_sentence_l for marker in _CTA_MARKERS) or ("?" in sentences[-1])
    cta_score = 88 if has_cta else 52
    if not has_cta and sentence_count >= 2:
        diagnostics.append(
            Diagnostic(
                severity="warning",
                category="Payoff / CTA",
                title="Ending lacks a clear next step or open loop",
                detail="Strong retention scripts close with a sharp takeaway, question, or action.",
                fix="End with a 1-line directive ('Save this...', 'Test this...', or a sharp question).",
                excerpt=sentences[-1][:110],
                estimated_gain=5,
            )
        )

    # --- Composite Weighted Score ---
    overall = _clamp(
        hook_score * 0.36
        + clarity_score * 0.24
        + rhythm_score * 0.18
        + energy_score * 0.14
        + cta_score * 0.08
    )

    severity_rank = {"critical": 0, "warning": 1, "win": 2}
    diagnostics.sort(key=lambda d: (severity_rank.get(d.severity, 3), -d.estimated_gain))

    return AuditResult(
        platform_id=profile.id,
        platform_name=profile.name,
        overall_score=overall,
        grade_label=_grade_from_score(overall),
        hook_score=hook_score,
        clarity_score=clarity_score,
        rhythm_score=rhythm_score,
        energy_score=energy_score,
        cta_score=cta_score,
        word_count=word_count,
        sentence_count=sentence_count,
        estimated_seconds=estimated_seconds,
        hook_seconds=hook_seconds,
        reading_grade=fk_grade,
        reading_ease=reading_ease,
        burstiness=burstiness,
        fluff_ratio=fluff_ratio,
        passive_count=passive_count,
        lexical_diversity=guiraud_r,
        beats=beats,
        diagnostics=diagnostics,
    )


def compare_variants(variants: list[str], platform_id: str = "short_form") -> ComparisonResult:
    """Score and rank 2–6 hook variants, explaining why the winner leads."""
    cleaned = [(f"Variant {chr(65 + idx)}", text.strip()) for idx, text in enumerate(variants) if text and text.strip()]
    items = [
        VariantComparisonItem(
            label=label,
            text=text,
            audit=analyze_script(text, platform_id=platform_id),
        )
        for label, text in cleaned
    ]
    items.sort(key=lambda item: (item.audit.overall_score, item.audit.hook_score, -item.audit.hook_seconds), reverse=True)

    if len(items) >= 2:
        winner = items[0]
        runner_up = items[1]
        winner.delta_from_runner_up = winner.audit.overall_score - runner_up.audit.overall_score
        reasons: list[str] = []
        hook_diff = winner.audit.hook_score - runner_up.audit.hook_score
        if hook_diff > 0:
            reasons.append(f"+{hook_diff} pts Hook Strength")
        clarity_diff = winner.audit.clarity_score - runner_up.audit.clarity_score
        if clarity_diff > 0:
            reasons.append(f"+{clarity_diff} pts Clarity")
        sec_diff = round(runner_up.audit.hook_seconds - winner.audit.hook_seconds, 1)
        if sec_diff > 0.3:
            reasons.append(f"{sec_diff:.1f}s faster hook payoff")
        if winner.audit.fluff_ratio < runner_up.audit.fluff_ratio:
            reasons.append("Lower filler density")
        if not reasons:
            reasons.append("Higher composite retention & pacing balance")
        winner.win_reasons = reasons
    elif len(items) == 1:
        items[0].win_reasons = ["Only non-empty variant provided"]

    return ComparisonResult(
        platform_id=platform_id,
        ranked=items,
        winner=items[0] if items else None,
    )


def rewrite_with_byok(
    text: str,
    audit: AuditResult,
    base_url: str,
    model: str,
    api_key: str = "",
    timeout_sec: int = 25,
) -> tuple[bool, str]:
    """Optionally rewrite a script via any OpenAI-compatible or local Ollama endpoint."""
    clean_base = (base_url or "").strip().rstrip("/")
    clean_model = (model or "").strip()
    if not clean_base or not clean_model:
        return False, "Configure Base URL and Model in Pro & Settings first."

    endpoint = clean_base if clean_base.endswith("/chat/completions") else f"{clean_base}/chat/completions"

    top_issues = "; ".join(
        f"{d.title} ({d.fix})" for d in audit.diagnostics if d.severity in ("critical", "warning")
    )[:500]

    prompt = (
        f"You are an expert US retention editor for {audit.platform_name}.\n"
        f"Current HookPulse Score: {audit.overall_score}/100 (Hook {audit.hook_score}, Clarity {audit.clarity_score}).\n"
        f"Issues to fix: {top_issues or 'Tighten pacing and sharpen the opening curiosity gap.'}\n\n"
        "Rewrite the script below so the first sentence hooks in under 3 seconds, eliminates filler, "
        "uses crisp active voice, and keeps the creator's original core message. Return ONLY the rewritten script.\n\n"
        f"SCRIPT:\n{text.strip()}"
    )

    payload: dict[str, Any] = {
        "model": clean_model,
        "messages": [
            {"role": "system", "content": "You write high-retention hooks with zero fluff."},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.6,
    }
    headers = {"Content-Type": "application/json"}
    if api_key.strip():
        headers["Authorization"] = f"Bearer {api_key.strip()}"

    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            raw = resp.read().decode("utf-8")
        parsed = json.loads(raw)
        choices = parsed.get("choices") or []
        if not choices:
            return False, "LLM response contained no choices."
        content = choices[0].get("message", {}).get("content", "").strip()
        if not content:
            return False, "LLM returned empty text."
        return True, content
    except urllib.error.HTTPError as exc:
        return False, f"HTTP {exc.code}: {exc.reason}"
    except urllib.error.URLError as exc:
        return False, f"Connection error: {exc.reason}"
    except Exception as exc:  # pragma: no cover - defensive fallback
        return False, f"Rewrite failed: {exc}"
