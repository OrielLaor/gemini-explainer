"""Explainer service: explains the presentations uploaded through the Web API.

Run with: python -m explainer.service

Every few seconds it asks the DB for pending uploads, explains each one, saves
the result as data/outputs/<uid>.json and updates the upload's status in the DB.
"""

import logging
import sys
import time
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path

from pptx.exc import PackageNotFoundError
from sqlalchemy import select
from sqlalchemy.orm import Session

from db.engine import engine
from db.models import Upload, UploadStatus
from db.paths import OUTPUTS_DIR, UPLOADS_DIR
from explainer.gemini_client import MissingApiKeyError, create_client
from explainer.pipeline import explain_presentation

SLEEP_SECONDS = 10

# Log files: logs/explainer/explainer.log, a new file every midnight, 5 old days kept.
LOGS_DIR = Path(__file__).resolve().parent.parent / "logs" / "explainer"
LOG_FILE = LOGS_DIR / "explainer.log"
LOG_BACKUP_DAYS = 5
LOG_FORMAT = "%(asctime)s %(levelname)s: %(message)s"

# Named explicitly: under "python -m" __name__ would be "__main__"
logger = logging.getLogger("explainer.service")


def reset_stuck_uploads() -> None:
    """Return uploads that were left in the middle of processing to pending.

    Called once at startup: nothing is being processed yet, so an upload that is
    still "processing" was interrupted when the service stopped.
    """
    with Session(engine) as session:
        stuck = select(Upload).where(Upload.status == UploadStatus.PROCESSING)
        for upload in session.scalars(stuck):
            upload.status = UploadStatus.PENDING
            logger.info("Retrying interrupted %s (uid %s)", upload.filename, upload.uid.hex)
        session.commit()


def describe_error(upload: Upload, error: Exception) -> str:
    """Return the error message that the user sees, without paths of this computer."""
    if isinstance(error, PackageNotFoundError):
        return "not a valid .pptx file"
    message = f"{type(error).__name__}: {error}"
    return message.replace(str(upload.upload_path), upload.filename)


def process_upload(upload: Upload) -> None:
    """Explain one upload and save its output.

    The JSON is written to a temporary name first and renamed only when complete,
    so a half-written <uid>.json never exists.
    """
    temp_path = upload.output_path.with_suffix(".json.tmp")
    try:
        explain_presentation(upload.upload_path, temp_path)
        temp_path.replace(upload.output_path)
    finally:
        temp_path.unlink(missing_ok=True)


def run_iteration() -> None:
    """Process every pending upload, oldest first. A failure never stops the others."""
    with Session(engine) as session:
        pending = select(Upload).where(Upload.status == UploadStatus.PENDING)
        for upload in session.scalars(pending.order_by(Upload.upload_time)).all():
            name, uid = upload.filename, upload.uid.hex
            logger.info("Processing %s (uid %s)", name, uid)
            started = time.monotonic()
            # Committed before the work starts, so the Web API can see it
            upload.mark_processing()
            session.commit()

            try:
                process_upload(upload)
            except Exception as error:  # noqa: BLE001 - one bad file must not stop the service
                upload.mark_failed(describe_error(upload, error))
                logger.error("Failed %s (uid %s): %s: %s", name, uid, type(error).__name__, error)
            else:
                upload.mark_done()
                logger.info("Done %s (uid %s) in %.1fs", name, uid, time.monotonic() - started)
            session.commit()


def _configure_logging() -> None:
    """Log to the console and to a daily file, with a timestamp.

    Our own logs are shown from INFO; third-party libraries only from WARNING.
    """
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    file_handler = TimedRotatingFileHandler(
        LOG_FILE, when="midnight", backupCount=LOG_BACKUP_DAYS, encoding="utf-8"
    )
    logging.basicConfig(
        level=logging.WARNING,
        format=LOG_FORMAT,
        handlers=[logging.StreamHandler(), file_handler],
    )
    logging.getLogger("explainer").setLevel(logging.INFO)


def main() -> None:
    """Run the service until it is stopped with Ctrl+C."""
    _configure_logging()
    try:
        create_client()  # fail fast: without a key every upload would fail
    except MissingApiKeyError as error:
        sys.exit(str(error))

    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    reset_stuck_uploads()
    logger.info("Looking for pending uploads every %ds", SLEEP_SECONDS)

    try:
        while True:
            run_iteration()
            time.sleep(SLEEP_SECONDS)
    except KeyboardInterrupt:
        logger.info("Stopped")


if __name__ == "__main__":
    main()
