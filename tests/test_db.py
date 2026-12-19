"""Tests of the ORM classes and the rules that the DB enforces."""

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from db.models import Upload, User


def test_deleting_a_user_deletes_only_their_uploads(db_engine) -> None:
    with Session(db_engine) as session:
        user = User(email="dana@example.com")
        user.uploads = [Upload(filename="a.pptx"), Upload(filename="b.pptx")]
        session.add_all([user, Upload(filename="anonymous.pptx")])
        session.commit()

        session.delete(user)
        session.commit()

        assert session.scalars(select(Upload.filename)).all() == ["anonymous.pptx"]


def test_invalid_status_is_rejected(db_engine) -> None:
    with Session(db_engine) as session:
        session.add(Upload(filename="a.pptx", status="banana"))
        with pytest.raises(IntegrityError):
            session.commit()
