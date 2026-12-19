"""Tests of the Explainer service, on a temporary DB and without calling Gemini."""

from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from db.models import Upload, UploadStatus
from explainer import service


@pytest.fixture(autouse=True)
def fake_gemini(monkeypatch) -> None:
    """Replace the real processing: save an empty list, or fail if there is no file."""

    def fake_explain_presentation(pptx_path: Path, output_path: Path) -> None:
        if not pptx_path.exists():
            raise ValueError(f"cannot read {pptx_path}")
        output_path.write_text("[]", encoding="utf-8")

    monkeypatch.setattr(service, "explain_presentation", fake_explain_presentation)


def _add_upload(session: Session, filename: str, with_file: bool = True) -> Upload:
    """Add a pending upload to the DB, with or without its file on the disk."""
    upload = Upload(filename=filename)
    session.add(upload)
    session.commit()
    if with_file:
        upload.upload_path.write_bytes(b"content")
    return upload


def test_successful_upload_is_done(db_engine) -> None:
    with Session(db_engine) as session:
        upload = _add_upload(session, "good.pptx")
        service.run_iteration()
        session.refresh(upload)

        assert upload.status == UploadStatus.DONE
        assert upload.finish_time is not None
        assert upload.error_message is None
        assert upload.output_path.read_text(encoding="utf-8") == "[]"


def test_failed_upload_does_not_stop_the_next_one(db_engine) -> None:
    with Session(db_engine) as session:
        bad = _add_upload(session, "bad.pptx", with_file=False)
        good = _add_upload(session, "good.pptx")
        service.run_iteration()
        session.refresh(bad)
        session.refresh(good)

        assert bad.status == UploadStatus.FAILED
        assert bad.finish_time is not None
        # The message has the filename and not the full path on this computer
        assert bad.error_message == "ValueError: cannot read bad.pptx"
        assert not bad.output_path.exists()
        assert good.status == UploadStatus.DONE


def test_stuck_upload_returns_to_pending(db_engine) -> None:
    with Session(db_engine) as session:
        _add_upload(session, "stuck.pptx").mark_processing()
        _add_upload(session, "done.pptx").mark_done()
        session.commit()

        service.reset_stuck_uploads()
        session.expire_all()

        statuses = dict(session.execute(select(Upload.filename, Upload.status)).all())
        assert statuses == {"stuck.pptx": "pending", "done.pptx": "done"}
