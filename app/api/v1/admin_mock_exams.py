"""Admin: assemble, publish and archive mock exams (0016).

A mock exam bundles one published test per module. Publishing checks all
four at once, so a mock exam is only ever live when it is complete.
Every write is recorded by the audit middleware.
"""

from datetime import datetime, timezone
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlmodel import Session, select

from ...core.roles import require_admin
from ...core.security import get_current_user_id
from ...db.session import get_session
from ...models import MockExam, Test
from ...schemas.mocks import AdminMockExamCreate, AdminMockExamOut, AdminMockExamSlot, AdminMockExamUpdate
from ...services.audit import audit_note
from ...services.mock_exams import attempt_count, exam_problems, slot_tests
from ...services.mock_flow import MODULE_LABEL, MODULE_ORDER

router = APIRouter()


def _out(session: Session, exam: MockExam) -> AdminMockExamOut:
    tests = slot_tests(session, exam)
    return AdminMockExamOut(
        id=str(exam.id),
        title=exam.title,
        status=exam.status,
        display_order=exam.display_order,
        source=exam.source,
        slots=[
            AdminMockExamSlot(
                module=module,
                test_id=str(test.id) if test else None,
                test_title=test.title if test else None,
                test_status=test.status if test else None,
            )
            for module, test in tests.items()
        ],
        problems=exam_problems(session, exam),
        attempt_count=attempt_count(session, exam.id),
        created_at=exam.created_at,
        updated_at=exam.updated_at,
        published_at=exam.published_at,
    )


def _require_exam(session: Session, exam_id: UUID) -> MockExam:
    exam = session.get(MockExam, exam_id)
    if exam is None:
        raise HTTPException(status_code=404, detail="Mock exam not found.")
    return exam


@router.get("/admin/mock-exams", response_model=list[AdminMockExamOut])
def list_mock_exams(
    _: str = Depends(require_admin),
    session: Session = Depends(get_session),
) -> list[AdminMockExamOut]:
    exams = session.exec(select(MockExam).order_by(MockExam.display_order, MockExam.created_at)).all()
    return [_out(session, exam) for exam in exams]


@router.post("/admin/mock-exams", response_model=AdminMockExamOut, status_code=201)
def create_mock_exam(
    body: AdminMockExamCreate,
    request: Request,
    _: str = Depends(require_admin),
    user_id: str = Depends(get_current_user_id),
    session: Session = Depends(get_session),
) -> AdminMockExamOut:
    now = datetime.now(timezone.utc)
    last = session.exec(select(MockExam).order_by(MockExam.display_order.desc())).first()
    exam = MockExam(
        id=uuid4(),
        title=body.title.strip(),
        status="draft",
        display_order=(last.display_order + 1) if last else 0,
        created_by=UUID(user_id),
        created_at=now,
        updated_at=now,
    )
    session.add(exam)
    session.commit()
    session.refresh(exam)
    audit_note(request, created_mock_exam_id=exam.id, title=exam.title)
    return _out(session, exam)


@router.get("/admin/mock-exams/{exam_id}", response_model=AdminMockExamOut)
def get_mock_exam(
    exam_id: UUID,
    _: str = Depends(require_admin),
    session: Session = Depends(get_session),
) -> AdminMockExamOut:
    return _out(session, _require_exam(session, exam_id))


@router.patch("/admin/mock-exams/{exam_id}", response_model=AdminMockExamOut)
def update_mock_exam(
    exam_id: UUID,
    body: AdminMockExamUpdate,
    _: str = Depends(require_admin),
    session: Session = Depends(get_session),
) -> AdminMockExamOut:
    exam = _require_exam(session, exam_id)
    if exam.status == "archived":
        raise HTTPException(status_code=409, detail="Restore this mock exam before editing it.")
    sent = body.model_fields_set
    if "title" in sent and body.title is not None:
        exam.title = body.title.strip()
    if "display_order" in sent and body.display_order is not None:
        exam.display_order = body.display_order
    for module in MODULE_ORDER:
        field = f"{module}_test_id"
        if field not in sent:
            continue
        raw = getattr(body, field)
        if raw is None:
            setattr(exam, field, None)
            continue
        try:
            test = session.get(Test, UUID(raw))
        except ValueError:
            test = None
        if test is None:
            raise HTTPException(status_code=404, detail=f"The chosen {MODULE_LABEL[module]} test doesn't exist.")
        if test.module != module:
            raise HTTPException(status_code=422, detail=f"“{test.title}” isn't a {MODULE_LABEL[module]} test.")
        setattr(exam, field, test.id)

    # A live mock exam must stay complete: refuse a change that would break it.
    if exam.status == "published":
        problems = exam_problems(session, exam)
        if problems:
            session.rollback()
            raise HTTPException(
                status_code=409,
                detail={"message": "That change would leave this published mock exam incomplete.", "problems": problems},
            )
    exam.updated_at = datetime.now(timezone.utc)
    session.add(exam)
    session.commit()
    session.refresh(exam)
    return _out(session, exam)


@router.post("/admin/mock-exams/{exam_id}/publish", response_model=AdminMockExamOut)
def publish_mock_exam(
    exam_id: UUID,
    _: str = Depends(require_admin),
    session: Session = Depends(get_session),
) -> AdminMockExamOut:
    exam = _require_exam(session, exam_id)
    if exam.status == "published":
        return _out(session, exam)
    problems = exam_problems(session, exam)
    if problems:
        raise HTTPException(status_code=422, detail={"message": "This mock exam isn't ready to publish.", "problems": problems})
    now = datetime.now(timezone.utc)
    exam.status = "published"
    exam.published_at = now
    exam.updated_at = now
    session.add(exam)
    session.commit()
    session.refresh(exam)
    return _out(session, exam)


@router.post("/admin/mock-exams/{exam_id}/archive", response_model=AdminMockExamOut)
def archive_mock_exam(
    exam_id: UUID,
    _: str = Depends(require_admin),
    session: Session = Depends(get_session),
) -> AdminMockExamOut:
    """Hides it from students. Mocks already in progress can still be finished."""

    exam = _require_exam(session, exam_id)
    exam.status = "archived"
    exam.updated_at = datetime.now(timezone.utc)
    session.add(exam)
    session.commit()
    session.refresh(exam)
    return _out(session, exam)


@router.post("/admin/mock-exams/{exam_id}/restore", response_model=AdminMockExamOut)
def restore_mock_exam(
    exam_id: UUID,
    _: str = Depends(require_admin),
    session: Session = Depends(get_session),
) -> AdminMockExamOut:
    """Back to draft, to edit and publish again."""

    exam = _require_exam(session, exam_id)
    if exam.status != "archived":
        raise HTTPException(status_code=409, detail="Only an archived mock exam can be restored.")
    exam.status = "draft"
    exam.updated_at = datetime.now(timezone.utc)
    session.add(exam)
    session.commit()
    session.refresh(exam)
    return _out(session, exam)


@router.delete("/admin/mock-exams/{exam_id}", status_code=204)
def delete_mock_exam(
    exam_id: UUID,
    _: str = Depends(require_admin),
    session: Session = Depends(get_session),
) -> Response:
    exam = _require_exam(session, exam_id)
    if exam.status == "published":
        raise HTTPException(status_code=409, detail="Archive this mock exam before deleting it.")
    if attempt_count(session, exam.id):
        raise HTTPException(status_code=409, detail="Students have taken this mock exam, so it can only be archived.")
    session.delete(exam)
    session.commit()
    return Response(status_code=204)
