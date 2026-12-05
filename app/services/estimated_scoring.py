"""System-estimated bands for Writing and Speaking (2026-11-26).

Product decision: every module is scored by the system, never by an admin,
and there are no paid or keyed AI services yet. These are rule-based
estimates calculated on the server from what the server itself stores, so
a student can't change their band. They follow the four public IELTS
criteria for each module, but they measure observable features (length,
organisation, vocabulary range, sentence variety, pace), not meaning.
They are always labelled as estimates. A free AI provider can replace
`method` later without changing the stored shape.

Every result is a dict:
    {"method": "rules-v1", "band": 6.0, "criteria": {...}, "notes": [...], ...}
"""

import re
import statistics
from typing import Any

from .writing_diagnostics import LINKING_WORDS, count_words

METHOD = "rules-v1"

_WORD_RE = re.compile(r"[A-Za-z0-9]+(?:['’\-][A-Za-z0-9]+)*")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
_PARAGRAPH_SPLIT_RE = re.compile(r"\n\s*\n")
# Words that usually start a dependent clause: a rough sign of complex sentences.
_COMPLEX_MARKERS = {
    "because", "although", "though", "which", "who", "whom", "whose", "when", "while", "whereas",
    "unless", "since", "if", "whether", "that", "after", "before", "until", "so", "despite",
}
_FILLERS = {"um", "uh", "erm", "er", "hmm", "like"}

# Rules can't recognise the qualities that separate the top bands, so an
# estimate never goes above these.
MAX_BAND = 7.5
TRANSCRIPT_CAP = 7.0


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def half_band(value: float) -> float:
    """IELTS-style rounding to a half band (.25 -> .5, .75 -> next whole)."""

    whole = int(value)
    fraction = value - whole
    return whole + (0.0 if fraction < 0.25 else 0.5 if fraction < 0.75 else 1.0)


def _to_band(share: float) -> float:
    """A 0-1 criterion score on the 3-8 band range rules can support."""

    return half_band(3 + 5 * _clamp(share))


def _mattr(words: list[str], window: int = 50) -> float:
    """Moving-average type-token ratio: vocabulary range that doesn't
    shrink just because a text is longer."""

    lowered = [w.lower() for w in words]
    if not lowered:
        return 0.0
    if len(lowered) <= window:
        return len(set(lowered)) / len(lowered)
    ratios = [len(set(lowered[i : i + window])) / window for i in range(len(lowered) - window + 1)]
    return sum(ratios) / len(ratios)


def _error_signals(text: str, sentences: list[str], words: list[str]) -> int:
    """Simple, checkable slips: a sentence starting in lower case, a lower
    case "i", the same word twice in a row, no full stop at the end."""

    errors = sum(1 for s in sentences if s[:1].islower())
    errors += len(re.findall(r"(?:^|\s)i(?=[\s,.!?'])", text))
    errors += sum(1 for a, b in zip(words, words[1:], strict=False) if a.lower() == b.lower() and a.isalpha())
    if text.strip() and text.strip()[-1] not in ".!?":
        errors += 1
    return errors


def score_writing_task(text: str, task_number: int, min_words: int, letter_format: bool) -> dict[str, Any]:
    text = (text or "").strip()
    words = _WORD_RE.findall(text)
    word_count = len(words)
    if word_count < 20:
        band = 0.0 if word_count == 0 else 1.0
        criteria = {key: band for key in ("task", "coherence", "lexical", "grammar")}
        note = "No answer was written." if word_count == 0 else "The answer is too short to assess."
        return {"task_number": task_number, "word_count": word_count, "band": band, "criteria": criteria, "notes": [note]}

    paragraphs = [p for p in _PARAGRAPH_SPLIT_RE.split(text) if p.strip()]
    sentences = [s for s in _SENTENCE_SPLIT_RE.split(text) if _WORD_RE.search(s)]
    lengths = [count_words(s) for s in sentences] or [word_count]
    lower = text.lower()
    linking = {p for p in LINKING_WORDS if re.search(rf"\b{re.escape(p)}\b", lower)}
    complex_count = sum(1 for w in words if w.lower() in _COMPLEX_MARKERS)
    long_ratio = sum(1 for w in words if len(w) >= 7) / word_count
    errors = _error_signals(text, sentences, words)
    length_ratio = word_count / min_words if min_words else 1.0
    notes: list[str] = []

    # Task achievement / response: enough words, and the expected shape.
    if letter_format:
        first = text.splitlines()[0].strip().lower()
        last = " ".join(text.splitlines()[-3:]).lower()
        shape = (first.startswith("dear") + bool(re.search(r"\b(yours|regards|best wishes|many thanks)\b", last))) / 2
        if shape < 1:
            notes.append("A letter needs a greeting and a sign-off.")
    else:
        shape = _clamp(len(paragraphs) / 4)
        if len(paragraphs) < 3:
            notes.append("An essay usually has an introduction, body paragraphs and a conclusion.")
    task = 0.7 * _clamp(length_ratio) ** 2 + 0.3 * shape

    expected_paragraphs = 3 if task_number == 1 else 4
    average = sum(lengths) / len(lengths)
    coherence = (
        0.4 * _clamp(len(paragraphs) / expected_paragraphs)
        + 0.4 * _clamp(len(linking) / 5)
        + 0.2 * (1.0 if 12 <= average <= 26 else 0.5)
    )
    lexical = 0.6 * _clamp((_mattr(words) - 0.55) / 0.25) + 0.4 * _clamp((long_ratio - 0.10) / 0.15)
    spread = statistics.pstdev(lengths) if len(lengths) > 1 else 0.0
    grammar = (
        0.4 * _clamp(spread / 8)
        + 0.3 * _clamp(complex_count / word_count * 100 / 4)
        + 0.3 * (1 - _clamp(errors / word_count * 100 / 3))
    )

    criteria = {"task": _to_band(task), "coherence": _to_band(coherence), "lexical": _to_band(lexical), "grammar": _to_band(grammar)}
    if length_ratio < 0.5:
        # Far too short: limited in every criterion, more the shorter it is
        # (a quarter of the words -> 2.5, just under half -> 3.5).
        cap = half_band(1 + 6 * length_ratio)
        criteria = {k: min(v, cap) for k, v in criteria.items()}
        notes.append(f"With {word_count} of the {min_words} words needed, the band is limited to {cap:g}.")
    elif length_ratio < 1:
        # Under length: the task can't be fully covered.
        criteria["task"] = min(criteria["task"], 5.0 if length_ratio < 0.9 else 6.0)
        notes.append(f"{word_count} words, below the {min_words} needed: this limits the task score.")
    band = min(half_band(sum(criteria.values()) / 4), MAX_BAND)
    return {"task_number": task_number, "word_count": word_count, "band": band, "criteria": criteria, "notes": notes}


def score_writing(tasks: list[dict[str, Any]]) -> dict[str, Any]:
    """tasks: [{"task_number", "text", "min_words", "letter_format"}]. Task 2
    counts twice as much as Task 1, as in IELTS."""

    scored = [score_writing_task(t["text"], t["task_number"], t["min_words"], t["letter_format"]) for t in tasks]
    weights = {1: 1, 2: 2}
    total_weight = sum(weights.get(t["task_number"], 1) for t in scored) or 1
    weighted = sum(t["band"] * weights.get(t["task_number"], 1) for t in scored) / total_weight
    return {"method": METHOD, "band": half_band(weighted), "tasks": sorted(scored, key=lambda t: t["task_number"])}


# Rough answer lengths a candidate aims for, per part.
_TARGET_SECONDS = {1: 20.0, 2: 90.0, 3: 40.0}
# Without a transcript only timing is known, so the estimate is capped.
TIMING_ONLY_CAP = 6.0
TYPED_CAP = 4.0


def score_speaking(answers: list[dict[str, Any]]) -> dict[str, Any]:
    """answers: one per speaking prompt, {"part", "completed", "mode",
    "duration", "transcript", "long_pauses"}. Unanswered prompts count."""

    total = len(answers)
    done = [a for a in answers if a.get("completed")]
    notes: list[str] = []
    if not total or not done:
        criteria = {key: 0.0 for key in ("fluency", "lexical", "grammar", "pronunciation")}
        return {"method": METHOD, "band": 0.0, "criteria": criteria, "basis": "none", "notes": ["No spoken answers were recorded."]}

    coverage = len(done) / total
    spoken = [a for a in done if a.get("mode") in ("audio", "live")]
    typed_only = not spoken
    time_shares = [
        _clamp((a.get("duration") or 0) / _TARGET_SECONDS.get(a.get("part", 1), 30.0)) for a in (spoken or done)
    ]
    time_share = sum(time_shares) / len(time_shares)
    speaking_seconds = sum(a.get("duration") or 0 for a in spoken)
    pauses = sum(a.get("long_pauses") or 0 for a in spoken)
    pause_rate = pauses / (speaking_seconds / 60) if speaking_seconds else 0.0

    transcript = " ".join(a.get("transcript") or "" for a in spoken).strip()
    words = _WORD_RE.findall(transcript)
    transcribed_seconds = sum(a.get("duration") or 0 for a in spoken if a.get("transcript"))
    has_transcript = len(words) >= 30 and transcribed_seconds > 0

    fluency = 0.6 * time_share + 0.4 * (1 - _clamp(pause_rate / 6))
    if has_transcript:
        wpm = len(words) / (transcribed_seconds / 60)
        pace = 1.0 if 100 <= wpm <= 170 else _clamp(wpm / 100) if wpm < 100 else _clamp(1 - (wpm - 170) / 100)
        fillers = sum(1 for w in words if w.lower() in _FILLERS) / len(words)
        fluency = 0.4 * time_share + 0.3 * pace + 0.3 * (1 - _clamp(fillers * 10 + pause_rate / 10))
        lexical = 0.7 * _clamp((_mattr(words) - 0.45) / 0.30) + 0.3 * _clamp((sum(1 for w in words if len(w) >= 7) / len(words)) / 0.12)
        grammar = _clamp(sum(1 for w in words if w.lower() in _COMPLEX_MARKERS) / len(words) * 100 / 5)
        pronunciation = 0.6 * pace + 0.4 * time_share
        basis = "transcript"
        notes.append("Pronunciation is estimated from your pace and how much you said; it can't be heard from a transcript.")
    else:
        lexical = grammar = pronunciation = fluency
        basis = "typed" if typed_only else "timing"

    # Every unanswered question counts against every criterion.
    criteria = {
        "fluency": _to_band(fluency * coverage),
        "lexical": _to_band(lexical * coverage),
        "grammar": _to_band(grammar * coverage),
        "pronunciation": _to_band(pronunciation * coverage),
    }
    band = min(half_band(sum(criteria.values()) / 4), TRANSCRIPT_CAP)
    if basis == "timing" and band > TIMING_ONLY_CAP:
        band = TIMING_ONLY_CAP
        notes.append("Without a saved transcript only your timing can be measured, so the estimate is capped at 6.")
    elif basis == "typed":
        band = min(band, TYPED_CAP)
        notes.append("Typed answers can't show speaking ability, so the estimate is capped at 4.")
    if coverage < 1:
        notes.append(f"You answered {len(done)} of {total} questions.")
    return {"method": METHOD, "band": band, "criteria": criteria, "basis": basis, "notes": notes}
