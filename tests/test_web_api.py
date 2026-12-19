"""Tests of the Web API endpoints, on a temporary DB."""

import io

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from db.models import Upload, User
from web_api.app import app

EMAIL = "dana@example.com"


@pytest.fixture
def client(db_engine):
    """A Flask test client, which calls the API without running a server."""
    return app.test_client()


def _upload(client, filename: str = "a.pptx", email: str | None = None) -> str:
    """Upload a small file and return its uid."""
    data = {"file": (io.BytesIO(b"content"), filename)}
    if email is not None:
        data["email"] = email
    response = client.post("/upload", data=data)
    assert response.status_code == 200
    return response.json["uid"]


def test_uploads_with_the_same_email_share_one_user(client, db_engine) -> None:
    _upload(client, email=EMAIL)
    _upload(client, email=EMAIL)

    with Session(db_engine) as session:
        users = session.scalars(select(User)).all()
        assert [user.email for user in users] == [EMAIL]
        assert len(users[0].uploads) == 2


@pytest.mark.parametrize("email", [None, ""])
def test_upload_without_email_has_no_user(client, db_engine, email) -> None:
    _upload(client, email=email)

    with Session(db_engine) as session:
        upload = session.scalars(select(Upload)).one()
        assert upload.user is None
        assert upload.upload_path.read_bytes() == b"content"


def test_status_by_email_and_filename_returns_the_latest(client) -> None:
    _upload(client, email=EMAIL)
    latest_uid = _upload(client, email=EMAIL)
    _upload(client, filename="other.pptx", email=EMAIL)
    _upload(client, email="someone-else@example.com")

    response = client.get("/status", query_string={"email": EMAIL, "filename": "a.pptx"})

    assert response.status_code == 200
    assert response.json["uid"] == latest_uid
    assert response.json["status"] == "pending"


@pytest.mark.parametrize("uid", ["0" * 32, "banana"])
def test_status_of_unknown_uid_is_404(client, uid) -> None:
    assert client.get(f"/status/{uid}").status_code == 404


@pytest.mark.parametrize("query", [{}, {"email": EMAIL}, {"filename": "a.pptx"}])
def test_status_with_missing_parameters_is_400(client, query) -> None:
    response = client.get("/status", query_string=query)

    assert response.status_code == 400
    assert response.json["error"]


def test_upload_without_a_file_is_400(client) -> None:
    assert client.post("/upload", data={"email": EMAIL}).status_code == 400


@pytest.mark.parametrize("email", ["banana", "x@mailinator.com"])
def test_upload_with_a_bad_email_is_400_and_saves_nothing(client, db_engine, email) -> None:
    data = {"file": (io.BytesIO(b"content"), "a.pptx"), "email": email}
    response = client.post("/upload", data=data)

    assert response.status_code == 400
    assert "invalid email" in response.json["error"]
    with Session(db_engine) as session:
        assert session.scalars(select(Upload)).all() == []
        assert session.scalars(select(User)).all() == []


def test_email_case_does_not_matter(client, db_engine) -> None:
    _upload(client, email="Dana@Example.com")
    latest_uid = _upload(client, email="dana@example.com")

    with Session(db_engine) as session:
        assert session.scalars(select(User.email)).all() == ["dana@example.com"]
    for email in ("Dana@Example.com", "dana@example.com"):
        response = client.get("/status", query_string={"email": email, "filename": "a.pptx"})
        assert response.json["uid"] == latest_uid


def test_status_with_a_bad_email_is_400(client) -> None:
    response = client.get("/status", query_string={"email": "banana", "filename": "a.pptx"})

    assert response.status_code == 400


def test_history_returns_only_the_users_uploads_newest_first(client) -> None:
    first_uid = _upload(client, filename="first.pptx", email=EMAIL)
    _upload(client, email="someone-else@example.com")
    _upload(client)
    second_uid = _upload(client, filename="second.pptx", email=EMAIL)

    response = client.get("/history", query_string={"email": EMAIL})

    assert response.status_code == 200
    assert [upload["uid"] for upload in response.json] == [second_uid, first_uid]
    assert response.json[0]["filename"] == "second.pptx"
    assert response.json[0]["status"] == "pending"
    assert "explanation" not in response.json[0]


def test_history_without_uploads_is_empty(client) -> None:
    response = client.get("/history", query_string={"email": EMAIL})

    assert response.status_code == 200
    assert response.json == []


@pytest.mark.parametrize("query", [{}, {"email": ""}, {"email": "banana"}])
def test_history_with_a_missing_or_bad_email_is_400(client, query) -> None:
    response = client.get("/history", query_string=query)

    assert response.status_code == 400
    assert response.json["error"]
