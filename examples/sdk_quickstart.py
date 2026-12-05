#!/usr/bin/env python3
"""Zero-API-key offline Python SDK quickstart for Academic Prose Humanizer v2.0.

Exercises:
  1. `detect_document`         (Mode B Tier1 Zero-ML + Purple-Spin audit)
  2. `humanize_text`           (Closed-loop offline structural-lite + SHA-256 locked sentence)
  3. `check_grammar_and_style` (Offline scholarly grammar, spelling & cliché linter)
  4. `check_similarity`        (Offline k-shingle Jaccard containment & overlap check)
  5. `HistoryStore`            (Local SQLite WAL persistence in an isolated temp directory)

Run from the repository root (after `pip install -e .`):
    python examples/sdk_quickstart.py
"""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile

# Allow running directly from a fresh checkout without installing first
REPO_SRC = Path(__file__).resolve().parents[1] / "src"
if REPO_SRC.is_dir() and str(REPO_SRC) not in sys.path:
    sys.path.insert(0, str(REPO_SRC))

from prose_humanizer import (  # noqa: E402
    OFFLINE_PROXY_DISCLAIMER,
    HistoryStore,
    __version__,
    check_grammar_and_style,
    check_similarity,
    detect_document,
    humanize_text,
)


def main() -> int:
    print(f"=== Academic Prose Humanizer v{__version__} — Offline SDK Quickstart ===\n")

    locked_clean_sentence = (
        "Across five participating institutions, baseline audit traces recorded an expected "
        "calibration error of 0.031 +/- 0.004 while keeping sensitivity within <0.98 of the reference."
    )
    flagged_spun_paragraph = (
        f"{locked_clean_sentence} "
        "It is worth noting that this study delves into a data-driven framework in order to optimise "
        "TRIPOD+AI and HL7 FHIR reporting. "
        "A core feature of the audit pipeline is zero-PHI validation across DICOM-SR archives, "
        "playing a pivotal role in underscoring numerical stability <= 10^-10 while visualising colour drift."
    )

    # 1. Mode B Offline Risk & Turnitin-Purple Spin Detection
    before = detect_document(text=flagged_spun_paragraph, mode="zero_ml")
    print(
        f"[1] Mode B Before : score={before['score_0_100']:.2f}/100 | "
        f"verdict={before['verdict']} | spin_alerts={len(before['spin_alerts'])}"
    )

    # 2. Closed-Loop Offline Humanization with Explicit SHA-256 Locked Sentence
    res = humanize_text(
        flagged_spun_paragraph,
        provider="deterministic_offline",
        readability="phd",
        purpose="journal_q1",
        strength="enhanced",
        voice_policy="third_person_strict",
        locked_sentences=[locked_clean_sentence],
        max_passes=2,
    )
    pres = res["preservation_report"]
    print(
        f"[2] Mode B After  : score={res['after_detect']['score_0_100']:.2f}/100 | "
        f"verdict={res['after_detect']['verdict']} | spin_alerts={pres['after_spin_alerts']}"
    )
    print(
        f"    Preservation  : invariants_ok={pres['all_invariants_passed']} | "
        f"locked_verified={pres['locked_sentences_verified']}/{pres['locked_sentences_total']} | "
        f"protected_tokens={pres['protected_token_count']}"
    )
    print(f"    Humanized     : {res['humanized_text']}\n")

    assert locked_clean_sentence in res["humanized_text"], "Locked clean sentence must remain verbatim!"
    assert pres["all_invariants_passed"], "All D1-D10 invariants must pass!"
    assert pres["after_spin_alerts"] == 0, "Purple-spin alerts should be cleared!"

    # 3. Offline Academic Grammar & Style Check
    gram = check_grammar_and_style(
        res["humanized_text"],
        voice_policy="third_person_strict",
        spelling_preference="auto",
    )
    print(
        f"[3] Grammar Check : score={gram['score_0_100']:.1f}/100 | "
        f"issues={gram['issue_count']} | severities={gram['counts_by_severity']}"
    )

    # 4. Offline Word k-Shingle Similarity / Originality Check
    reference_passage = (
        "Multi-site calibration protocols require transparent reporting across DICOM-SR archives "
        "while maintaining strict zero-PHI boundaries and reproducible uncertainty estimates."
    )
    sim = check_similarity(
        res["humanized_text"],
        references=[{"id": "prior_study", "title": "Prior Study", "text": reference_passage}],
        shingle_size=5,
    )
    print(
        f"[4] Similarity    : originality={sim['originality_score_0_100']:.1f}/100 | "
        f"similarity={sim['similarity_pct']:.1f}% | matched_spans={len(sim['matched_spans'])}"
    )

    # 5. Local SQLite History Store (isolated temp directory -> leaves repo clean)
    with tempfile.TemporaryDirectory(prefix="aph_sdk_demo_") as tmp_dir:
        db_path = Path(tmp_dir) / "history.db"
        store = HistoryStore(db_path=db_path)
        saved = store.save_entry(
            title="SDK Quickstart Demo",
            tool="humanize",
            input_text=flagged_spun_paragraph,
            output_text=res["humanized_text"],
            metadata={"provider": res["provider"], "risk_delta": res["risk_delta"]},
        )
        store.set_pinned(saved["id"], True)
        listed = store.list_entries(query="SDK", pinned_only=True)
        assert len(listed) == 1 and listed[0]["id"] == saved["id"]
        print(
            f"[5] HistoryStore  : saved_id={saved['id']} | pinned={listed[0]['pinned']} | "
            f"listed_count={len(listed)}"
        )

    print(f"\nNote: {OFFLINE_PROXY_DISCLAIMER}")
    print("\nSDK quickstart completed successfully (0 API keys, 0 network calls).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
