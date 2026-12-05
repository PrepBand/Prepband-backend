"""Mock exams (0016): admins bundle four published tests, publish them
together, and students start full mocks from them. Plus the General
Training band tables."""

import pytest

from app.services.band_conversion import estimate_band

from .conftest import as_user, make_user, publish_test, start_mock


def _admin(session):
    return make_user(session, "Ada Admin", role="admin")


def _four(session):
    return {m: publish_test(session, m, "general") for m in ("listening", "reading", "writing", "speaking")}


def test_admin_builds_and_publishes_a_mock_exam(client, session):
    admin, student = _admin(session), make_user(session)
    tests = _four(session)

    created = client.post("/api/v1/admin/mock-exams", json={"title": "Mock Exam 7"}, headers=as_user(admin))
    assert created.status_code == 201, created.text
    exam = created.json()
    assert exam["status"] == "draft" and len(exam["problems"]) == 4

    # Can't publish while slots are empty.
    refused = client.post(f"/api/v1/admin/mock-exams/{exam['id']}/publish", headers=as_user(admin))
    assert refused.status_code == 422

    # A test of the wrong module is refused.
    wrong = client.patch(
        f"/api/v1/admin/mock-exams/{exam['id']}", json={"reading_test_id": str(tests["writing"].id)}, headers=as_user(admin)
    )
    assert wrong.status_code == 422

    body = {f"{m}_test_id": str(t.id) for m, t in tests.items()}
    filled = client.patch(f"/api/v1/admin/mock-exams/{exam['id']}", json=body, headers=as_user(admin)).json()
    assert filled["problems"] == []
    assert [s["test_title"] for s in filled["slots"]] == [tests[m].title for m in ("listening", "reading", "writing", "speaking")]

    # Not visible to students until published.
    assert client.get("/api/v1/mock-exams", headers=as_user(student)).json() == []
    published = client.post(f"/api/v1/admin/mock-exams/{exam['id']}/publish", headers=as_user(admin)).json()
    assert published["status"] == "published" and published["published_at"]
    listed = client.get("/api/v1/mock-exams", headers=as_user(student)).json()
    assert [e["title"] for e in listed] == ["Mock Exam 7"]
    assert listed[0]["total_minutes"] == 120

    # A published exam can't be left incomplete.
    emptied = client.patch(f"/api/v1/admin/mock-exams/{exam['id']}", json={"speaking_test_id": None}, headers=as_user(admin))
    assert emptied.status_code == 409

    # Once taken it can be archived but not deleted.
    start_mock(client, session, student, exam["id"])
    assert client.delete(f"/api/v1/admin/mock-exams/{exam['id']}", headers=as_user(admin)).status_code == 409
    archived = client.post(f"/api/v1/admin/mock-exams/{exam['id']}/archive", headers=as_user(admin)).json()
    assert archived["status"] == "archived" and archived["attempt_count"] == 1
    assert client.get("/api/v1/mock-exams", headers=as_user(student)).json() == []
    assert client.delete(f"/api/v1/admin/mock-exams/{exam['id']}", headers=as_user(admin)).status_code == 409
    restored = client.post(f"/api/v1/admin/mock-exams/{exam['id']}/restore", headers=as_user(admin)).json()
    assert restored["status"] == "draft"


def test_an_untaken_draft_can_be_deleted(client, session):
    admin = _admin(session)
    exam = client.post("/api/v1/admin/mock-exams", json={"title": "Scratch"}, headers=as_user(admin)).json()
    assert client.delete(f"/api/v1/admin/mock-exams/{exam['id']}", headers=as_user(admin)).status_code == 204
    assert client.get(f"/api/v1/admin/mock-exams/{exam['id']}", headers=as_user(admin)).status_code == 404


def test_writing_and_speaking_slots_must_be_complete(client, session):
    admin = _admin(session)
    tests = _four(session)
    exam = client.post("/api/v1/admin/mock-exams", json={"title": "Mock Exam 2"}, headers=as_user(admin)).json()
    body = {f"{m}_test_id": str(t.id) for m, t in tests.items()}
    client.patch(f"/api/v1/admin/mock-exams/{exam['id']}", json=body, headers=as_user(admin))
    # Unpublish the Writing test: the exam can't be published.
    tests["writing"].status = "archived"
    session.add(tests["writing"])
    session.commit()
    refused = client.post(f"/api/v1/admin/mock-exams/{exam['id']}/publish", headers=as_user(admin))
    assert refused.status_code == 422
    assert "Writing" in " ".join(d["msg"] for d in refused.json()["error"]["details"])


def test_students_cant_use_the_admin_api(client, session):
    student = make_user(session)
    assert client.get("/api/v1/admin/mock-exams", headers=as_user(student)).status_code == 403
    assert client.post("/api/v1/admin/mock-exams", json={"title": "Nope"}, headers=as_user(student)).status_code == 403


@pytest.mark.parametrize(
    ("module", "raw", "band"),
    [
        ("listening", 40, 9.0),
        ("listening", 30, 7.0),
        ("listening", 23, 6.0),
        ("listening", 16, 5.0),
        ("listening", 0, 0.0),
        ("reading", 40, 9.0),
        ("reading", 34, 7.0),
        ("reading", 30, 6.0),
        ("reading", 23, 5.0),
        ("reading", 15, 4.0),
        ("reading", 0, 0.0),
    ],
)
def test_general_training_band_tables(module, raw, band):
    assert estimate_band(raw, 40, module) == band


def test_band_scales_short_tests_to_40():
    # 10/13 is about 31/40.
    assert estimate_band(10, 13, "reading") == 6.0
    assert estimate_band(1, 2, "listening") == 5.5
    assert estimate_band(5, 0, "reading") is None
    assert estimate_band(5, 10, "writing") is None
