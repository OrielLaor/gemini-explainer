"""Fixtures shared by all the tests. pytest loads this file automatically."""

import pytest
from sqlalchemy import create_engine

from db.models import Base


@pytest.fixture
def db_engine(tmp_path, monkeypatch):
    """Make the system use a new temporary DB and folders, and return the DB's engine.

    Each name is replaced in the module that uses it: "from db.engine import engine"
    gives every module its own name, so replacing db.engine.engine has no effect there.
    """
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    Base.metadata.create_all(engine)
    monkeypatch.setattr("web_api.app.engine", engine)
    monkeypatch.setattr("explainer.service.engine", engine)

    # Emails are checked without the DNS, so the tests don't need the network
    monkeypatch.setattr("web_api.app.CHECK_DOMAIN", False)

    for name in ("UPLOADS_DIR", "OUTPUTS_DIR"):
        folder = tmp_path / name.lower()
        folder.mkdir()
        monkeypatch.setattr(f"db.models.{name}", folder)

    yield engine
    engine.dispose()
