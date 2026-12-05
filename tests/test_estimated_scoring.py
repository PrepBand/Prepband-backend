"""Rule-based Writing/Speaking estimates (2026-11-26): monotonic in the
right direction, capped where the rules can't see enough, never above 8."""

from app.services.estimated_scoring import MAX_BAND, half_band, score_speaking, score_writing, score_writing_task

STRONG_ESSAY = """Many people believe that working from home is the future of employment, while others argue that offices remain essential. In my view, although remote work offers clear benefits, a combination of both is the most sensible approach.

On the one hand, working from home saves commuting time, which allows employees to spend more hours with their families. Furthermore, companies can reduce expensive office rents, and consequently they may invest in better technology. For instance, several international firms have reported higher productivity since their staff started working remotely.

On the other hand, offices encourage spontaneous collaboration that is difficult to reproduce online. Junior employees, in particular, benefit from observing experienced colleagues, because many professional skills are learned informally. Moreover, a separate workplace helps people maintain healthy boundaries between their professional responsibilities and their private lives.

In conclusion, whereas remote work is convenient and economical, it cannot entirely replace the office. Therefore, employers should offer flexible arrangements that combine the advantages of both environments."""

WEAK_ESSAY = "i think work from home is good. it is good because it is good. i like it it is nice. home is good and work is good"

LETTER = """Dear Mr Patel,

I am writing to complain about the washing machine that I bought from your shop last week. Unfortunately, it stopped working after only three days, although I followed the instructions carefully.

When I telephoned your customer service department, the assistant was not helpful, and she suggested that I should repair it myself. I was very disappointed, because I have been a loyal customer for many years.

I would therefore be grateful if you could arrange a replacement or a full refund as soon as possible.

Yours sincerely,
Maria Lopez"""


def test_a_well_built_essay_beats_a_weak_one():
    strong = score_writing_task(STRONG_ESSAY, 2, 250, False)
    weak = score_writing_task(WEAK_ESSAY, 2, 250, False)
    assert strong["band"] > weak["band"]
    assert 5.5 <= strong["band"] <= MAX_BAND
    assert weak["band"] <= 4.0
    assert set(strong["criteria"]) == {"task", "coherence", "lexical", "grammar"}


def test_short_and_empty_answers_are_capped():
    assert score_writing_task("", 1, 150, True)["band"] == 0.0
    assert score_writing_task("Dear Sir, thanks.", 1, 150, True)["band"] == 1.0
    half = " ".join(STRONG_ESSAY.split()[:100])
    capped = score_writing_task(half, 2, 250, False)
    assert capped["band"] <= 4.0
    assert any("limited to" in n for n in capped["notes"])


def test_a_letter_without_greeting_or_sign_off_loses_task_marks():
    full = score_writing_task(LETTER, 1, 150, True)
    stripped = LETTER.replace("Dear Mr Patel,", "Hello,").replace("Yours sincerely,", "")
    bare = score_writing_task(stripped, 1, 150, True)
    assert full["criteria"]["task"] > bare["criteria"]["task"]


def test_task_2_counts_twice():
    result = score_writing(
        [
            {"task_number": 1, "text": LETTER, "min_words": 150, "letter_format": True},
            {"task_number": 2, "text": "", "min_words": 250, "letter_format": False},
        ]
    )
    task1 = result["tasks"][0]["band"]
    assert result["band"] == half_band(task1 / 3)
    assert result["method"] == "rules-v1"


def _answers(mode="audio", duration=45, transcript=None, done=3):
    return [
        {"part": part, "completed": i < done, "mode": mode, "duration": duration if part != 2 else duration * 2,
         "transcript": transcript, "long_pauses": 0}
        for i, part in enumerate((1, 2, 3))
    ]


SPOKEN = (
    "well I would say that my hometown is a lively place because there are many markets and festivals which attract "
    "visitors from different regions although the traffic can be quite frustrating when everybody travels at the same time "
    "personally I enjoy the variety of restaurants since they reflect the diverse communities that live there"
)


def test_speaking_timing_only_is_capped_at_6():
    result = score_speaking(_answers())
    assert result["basis"] == "timing"
    assert result["band"] <= 6.0


def test_speaking_with_a_transcript_can_go_higher():
    with_transcript = score_speaking(_answers(transcript=SPOKEN, duration=20))
    assert with_transcript["basis"] == "transcript"
    assert score_speaking(_answers())["band"] <= with_transcript["band"] <= 7.0
    assert set(with_transcript["criteria"]) == {"fluency", "lexical", "grammar", "pronunciation"}


def test_typed_or_missing_speaking_is_capped_low():
    assert score_speaking(_answers(mode="text"))["band"] <= 4.0
    assert score_speaking(_answers(done=0))["band"] == 0.0
    fewer = score_speaking(_answers(done=1))
    assert fewer["band"] < score_speaking(_answers())["band"]
    assert any("1 of 3" in n for n in fewer["notes"])
