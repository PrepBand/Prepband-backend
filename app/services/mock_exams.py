"""Mock exams (0016): a named bundle of four published tests, one per
module, that students take together as a full mock.

The four slots point at tests, not versions: a mock attempt pins each
test's current version when it starts (mock_flow), so republishing a test
or changing a slot only affects mocks started afterwards.
"""

from datetime import datetime, timezone
from uuid import UUID

from fastapi import HTTPException
from sqlmodel import Session, func, select

from ..models import MockAttempt, MockExam, Section, SpeakingPrompt, Test, WritingPrompt
from .mock_flow import MODULE_LABEL, MODULE_ORDER


def slot_tests(session: Session, exam: MockExam) -> dict[str, Test | None]:
    result: dict[str, Test | None] = {}
    for module in MODULE_ORDER:
        test_id = getattr(exam, f"{module}_test_id")
        result[module] = session.get(Test, test_id) if test_id else None
    return result


def _parts(session: Session, model, version_id: UUID, column) -> set[int]:
    section_ids = [s.id for s in session.exec(select(Section).where(Section.test_version_id == version_id)).all()]
    if not section_ids:
        return set()
    return set(session.exec(select(column).where(model.section_id.in_(section_ids))).all())


def exam_problems(session: Session, exam: MockExam) -> list[str]:
    """Why this mock exam can't be taken right now. Empty means every
    module points at a complete, published test of the right module."""

    problems: list[str] = []
    for module, test in slot_tests(session, exam).items():
        label = MODULE_LABEL[module]
        if test is None:
            problems.append(f"Choose a {label} test.")
            continue
        if test.module != module:
            problems.append(f"The {label} slot holds a {MODULE_LABEL.get(test.module, test.module)} test.")
            continue
        if test.status != "published" or test.current_version_id is None:
            problems.append(f"The {label} test “{test.title}” isn't published.")
            continue
        if module == "writing":
            tasks = _parts(session, WritingPrompt, test.current_version_id, WritingPrompt.task_number)
            if tasks != {1, 2}:
                problems.append(f"The Writing test “{test.title}” needs both Task 1 and Task 2.")
        elif module == "speaking":
            parts = _parts(session, SpeakingPrompt, test.current_version_id, SpeakingPrompt.part)
            if parts != {1, 2, 3}:
                problems.append(f"The Speaking test “{test.title}” needs Parts 1, 2 and 3.")
    return problems


def require_available_exam(session: Session, exam_id: UUID) -> MockExam:
    """A published mock exam a student can start now, or 404/409."""

    exam = session.get(MockExam, exam_id)
    if exam is None or exam.status != "published":
        raise HTTPException(status_code=404, detail="Mock exam not found.")
    problems = exam_problems(session, exam)
    if problems:
        raise HTTPException(
            status_code=409,
            detail={"message": "This mock exam isn't available right now.", "problems": problems},
        )
    return exam


def pinned_versions(session: Session, exam: MockExam) -> dict[str, UUID]:
    return {module: test.current_version_id for module, test in slot_tests(session, exam).items() if test}


def attempt_count(session: Session, exam_id: UUID) -> int:
    return session.exec(select(func.count()).select_from(MockAttempt).where(MockAttempt.mock_exam_id == exam_id)).one()


def now() -> datetime:
    return datetime.now(timezone.utc)
