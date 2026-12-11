"""Unit tests for the offline Python NLP/ML retention engine."""

from hookpulse.engine import (
    PLATFORMS,
    SAMPLE_SCRIPTS,
    analyze_script,
    compare_variants,
    count_syllables,
    flesch_metrics,
)


def test_viral_sample_outscores_weak_sample() -> None:
    weak = analyze_script(SAMPLE_SCRIPTS["weak"]["text"], platform_id="short_form")
    viral = analyze_script(SAMPLE_SCRIPTS["viral"]["text"], platform_id="short_form")

    assert viral.overall_score >= 80
    assert weak.overall_score < 65
    assert viral.overall_score - weak.overall_score >= 25
    assert viral.hook_score > weak.hook_score
    assert viral.clarity_score > weak.clarity_score


def test_throat_clearing_opener_triggers_critical_diagnostic() -> None:
    text = (
        "Hey guys, welcome back to my channel! In today's video I just wanted to talk "
        "about productivity tools."
    )
    audit = analyze_script(text, platform_id="short_form")
    categories = [d.category for d in audit.diagnostics]
    severities = [d.severity for d in audit.diagnostics]

    assert "Hook" in categories
    assert "critical" in severities
    assert audit.beats[0].risk_flag == "weak_open"


def test_syllable_and_readability_math() -> None:
    assert count_syllables("cat") == 1
    assert count_syllables("retention") >= 3
    assert count_syllables("a") == 1

    simple_grade, simple_ease = flesch_metrics("Cut the fluff. Hook fast. Ship now.")
    dense_grade, dense_ease = flesch_metrics(
        "Unquestionably, multidimensional algorithmic instrumentation necessitates "
        "comprehensive infrastructural recalibration across heterogeneous environments."
    )
    assert dense_grade > simple_grade
    assert simple_ease > dense_ease


def test_passive_voice_and_fluff_detection() -> None:
    fluffy = (
        "Basically, your retention was lowered by the algorithm because the script "
        "was really sort of written very poorly."
    )
    audit = analyze_script(fluffy, platform_id="social_post")
    assert audit.fluff_ratio > 0.05
    assert audit.passive_count >= 1
    diag_cats = {d.category for d in audit.diagnostics}
    assert "Fluff" in diag_cats
    assert "Active Voice" in diag_cats


def test_burstiness_and_spoken_timeline_across_all_platforms() -> None:
    script = (
        "Stop losing 70% of readers in the first two lines.\n"
        "Most creators bury their sharpest insight under three sentences of polite warmup "
        "before ever naming the problem.\n"
        "Cut the warmup.\n"
        "Save this checklist and test it today."
    )
    for pid, profile in PLATFORMS.items():
        audit = analyze_script(script, platform_id=pid)
        assert audit.platform_id == pid
        assert 0 <= audit.overall_score <= 100
        assert len(audit.beats) == 4
        assert audit.beats[-1].cumulative_sec == audit.estimated_seconds
        assert audit.burstiness > 0.2
        expected_sec = round((audit.word_count / profile.wpm) * 60.0, 1)
        assert abs(audit.estimated_seconds - expected_sec) <= 0.5


def test_ab_variant_comparison_ranks_strong_hook_first() -> None:
    weak_v = "Hey guys, in today's video I just wanted to share some basic tips."
    strong_v = (
        "78% of cold emails die in sentence one—here is the 12-word opener that doubles replies.\n"
        "Reply with your niche to test it."
    )
    result = compare_variants([weak_v, strong_v], platform_id="cold_pitch")

    assert result.winner is not None
    assert result.winner.label == "Variant B"
    assert len(result.ranked) == 2
    assert result.winner.delta_from_runner_up > 15
    assert len(result.winner.win_reasons) >= 1


def test_empty_and_punctuation_only_edge_cases() -> None:
    empty_audit = analyze_script("   \n  ")
    assert empty_audit.overall_score == 0
    assert empty_audit.word_count == 0
    assert empty_audit.diagnostics[0].severity == "critical"

    punct_audit = analyze_script("... !!! ???")
    assert punct_audit.overall_score == 0
    assert punct_audit.word_count == 0
