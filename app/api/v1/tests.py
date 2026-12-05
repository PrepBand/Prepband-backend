"""The student-safe content of a test version, served to a student only
through their own attempt (GET /attempts/{id}/content). Since 2026-11-26
there is no public test catalog: students take tests only inside a full
mock exam, so nobody can open a mock's passages outside of it."""

from uuid import UUID

from sqlmodel import Session, select

from ...models import MediaAsset, Passage, Question, Section, SpeakingPrompt, Test, WritingPrompt
from ...schemas.attempts import (
    MediaAssetPublic,
    PassagePublic,
    QuestionPublic,
    SectionPublic,
    SpeakingPromptPublic,
    TestDetail,
    WritingPromptPublic,
)


def build_test_detail(session: Session, test: Test, version_id: UUID) -> TestDetail:
    """The student-safe content of one specific test_version (no answer
    keys, transcripts or examiner notes). Attempts use this with the
    version they were started against, so a later republish never changes
    what a student sees mid-attempt."""

    sections = session.exec(
        select(Section).where(Section.test_version_id == version_id).order_by(Section.order_index)
    ).all()
    section_ids = [section.id for section in sections]

    passages_by_section: dict[UUID, list[Passage]] = {}
    media_by_section: dict[UUID, list[MediaAsset]] = {}
    questions_by_section: dict[UUID, list[Question]] = {}
    writing_by_section: dict[UUID, list[WritingPrompt]] = {}
    speaking_by_section: dict[UUID, list[SpeakingPrompt]] = {}
    if section_ids:
        for prompt in session.exec(
            select(WritingPrompt).where(WritingPrompt.section_id.in_(section_ids)).order_by(WritingPrompt.display_order)
        ).all():
            writing_by_section.setdefault(prompt.section_id, []).append(prompt)
        for prompt in session.exec(
            select(SpeakingPrompt).where(SpeakingPrompt.section_id.in_(section_ids)).order_by(SpeakingPrompt.display_order)
        ).all():
            speaking_by_section.setdefault(prompt.section_id, []).append(prompt)
        for passage in session.exec(select(Passage).where(Passage.section_id.in_(section_ids))).all():
            passages_by_section.setdefault(passage.section_id, []).append(passage)
        for media in session.exec(select(MediaAsset).where(MediaAsset.section_id.in_(section_ids))).all():
            media_by_section.setdefault(media.section_id, []).append(media)
        for question in session.exec(
            select(Question).where(Question.section_id.in_(section_ids)).order_by(Question.display_order)
        ).all():
            questions_by_section.setdefault(question.section_id, []).append(question)

    section_payloads = [
        SectionPublic(
            id=str(section.id),
            module=section.module,
            order_index=section.order_index,
            instructions=section.instructions,
            timing_seconds=section.timing_seconds,
            passages=[
                PassagePublic(
                    id=str(p.id), title=p.title, body=p.body, source=p.source, license=p.license, attribution=p.attribution
                )
                for p in passages_by_section.get(section.id, [])
            ],
            media_assets=[
                MediaAssetPublic(
                    id=str(m.id),
                    type=m.type,
                    public_url=m.public_url,
                    content_type=m.content_type,
                    duration_seconds=m.duration_seconds,
                    attribution=m.attribution,
                    license=m.license,
                )
                for m in media_by_section.get(section.id, [])
            ],
            questions=[
                QuestionPublic(
                    id=str(q.id), type=q.type, prompt=q.prompt, options=q.options, display_order=q.display_order, marks=q.marks
                )
                for q in questions_by_section.get(section.id, [])
            ],
            writing_prompts=[
                WritingPromptPublic(
                    id=str(w.id),
                    task_number=w.task_number,
                    prompt=w.prompt,
                    instructions=w.instructions,
                    min_words=w.min_words,
                    recommended_minutes=w.recommended_minutes,
                    visual=w.visual,
                    letter_format=w.letter_format,
                    display_order=w.display_order,
                )
                for w in writing_by_section.get(section.id, [])
            ],
            speaking_prompts=[
                SpeakingPromptPublic(
                    id=str(sp.id),
                    part=sp.part,
                    prompt=sp.prompt,
                    bullets=sp.bullets,
                    prep_seconds=sp.prep_seconds,
                    speak_seconds=sp.speak_seconds,
                    display_order=sp.display_order,
                    follow_ups=sp.follow_ups or [],
                    audio_url=sp.audio_url,
                )
                for sp in speaking_by_section.get(section.id, [])
            ],
        )
        for section in sections
    ]

    return TestDetail(
        id=str(test.id),
        title=test.title,
        module=test.module,
        track=test.track,
        kind=test.kind,
        difficulty=test.difficulty,
        duration_minutes=test.duration_minutes,
        sections=section_payloads,
    )
