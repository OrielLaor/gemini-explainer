"""Web API of the gemini-explainer system.

Receives presentation uploads, saves the files into the shared uploads folder and
records every upload in the database, where the Explainer finds it.
"""
import json
import logging
import re
import uuid
from datetime import datetime, timezone
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path

from flask import Flask, jsonify, request
from sqlalchemy import select
from sqlalchemy.orm import Session

from db.engine import engine
from db.models import Upload, UploadStatus, User
from db.paths import OUTPUTS_DIR, UPLOADS_DIR
from web_api.emails import CHECK_DOMAIN, normalize_email

# Log files: logs/web_api/web_api.log, a new file every midnight, 5 old days kept.
LOGS_DIR = Path(__file__).resolve().parent.parent / "logs" / "web_api"
LOG_FILE = LOGS_DIR / "web_api.log"
LOG_BACKUP_DAYS = 5
LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"

# Werkzeug colors some request lines (e.g. 404) with ANSI escape codes,
# which are noise in a file.
ANSI_ESCAPE = re.compile(r"\x1b\[[0-9;]*m")


class _PlainFormatter(logging.Formatter):
    """A formatter that removes terminal color codes, for log files."""

    def format(self, record: logging.LogRecord) -> str:
        return ANSI_ESCAPE.sub("", super().format(record))


def configure_logging() -> None:
    """Log our messages and Flask's request lines to the console and a daily file.

    Request lines ("POST /upload HTTP/1.1" 200) come from the "werkzeug" logger,
    our own messages from "web_api.app". Both get the same two handlers.
    """
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    file_handler = TimedRotatingFileHandler(
        LOG_FILE, when="midnight", backupCount=LOG_BACKUP_DAYS, encoding="utf-8"
    )
    file_handler.setFormatter(_PlainFormatter(LOG_FORMAT))
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(logging.Formatter(LOG_FORMAT))

    for name in ("werkzeug", "web_api"):
        logger = logging.getLogger(name)
        logger.setLevel(logging.INFO)
        logger.addHandler(file_handler)
        logger.addHandler(console_handler)
        logger.propagate = False  # don't print each line twice via the root logger


configure_logging()
logger = logging.getLogger(__name__)

app = Flask(__name__)

UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)


def get_or_create_user(session: Session, email: str) -> User:
    """Return the user with this email, adding a new one to the session if needed.

    The caller commits the session.
    """
    user = session.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(email=email)
        session.add(user)
    return user


@app.post("/upload")
def upload():
    """Save an attached file, record the upload in the DB and return its uid.

    The optional "email" field links the upload to a user. Without it the
    upload is anonymous.
    """
    file = request.files.get("file")
    # Path(...).name drops any directory part (e.g. "../../x") but keeps Hebrew names
    original_name = Path(file.filename).name if file and file.filename else ""
    if not original_name:
        logger.warning("Upload rejected: no file attached in field 'file'")
        return jsonify({"error": "no file attached in field 'file'"}), 400

    email = request.form.get("email", "").strip()
    if email:
        try:
            email = normalize_email(email, check_domain=CHECK_DOMAIN)
        except ValueError as error:
            logger.warning("Upload rejected: invalid email: %s", error)
            return jsonify({"error": f"invalid email: {error}"}), 400

    # The uid is set here and not by the column default, which only runs when the
    # upload is saved to the DB: upload_path needs it before that.
    new_upload = Upload(uid=uuid.uuid4(), filename=original_name)
    with Session(engine) as session:
        if email:
            new_upload.user = get_or_create_user(session, email)
        # The file is saved before the commit, so once the Explainer can see the
        # upload in the DB, its file is already complete.
        file.save(new_upload.upload_path)
        session.add(new_upload)
        session.commit()
        uid = new_upload.uid.hex
        size = new_upload.upload_path.stat().st_size

    logger.info("Uploaded %s (uid %s, %d bytes)", original_name, uid, size)
    return jsonify({"uid": uid})


def find_upload_by_uid(session: Session, uid: str) -> Upload | None:
    """Return the upload with this uid, or None if there is none."""
    try:
        parsed_uid = uuid.UUID(uid)
    except ValueError:  # not a uid at all
        return None
    return session.scalar(select(Upload).where(Upload.uid == parsed_uid))


def find_latest_upload(session: Session, email: str, filename: str) -> Upload | None:
    """Return the user's latest upload with this filename, or None if there is none."""
    return session.scalar(
        select(Upload)
        .join(Upload.user)
        .where(User.email == email, Upload.filename == filename)
        .order_by(Upload.upload_time.desc())
        .limit(1)
    )


def format_time(time: datetime | None) -> str | None:
    """Return a time from the DB as ISO text, or None if it isn't set.

    Times are saved in UTC, but SQLite doesn't keep the timezone, so it is added back.
    """
    return time.replace(tzinfo=timezone.utc).isoformat() if time else None


def describe_upload(upload: Upload) -> dict:
    """Return the metadata of an upload for a JSON response, without the explanation."""
    return {
        "uid": upload.uid.hex,
        "status": upload.status,
        "filename": upload.filename,
        "timestamp": format_time(upload.upload_time),
        "finish_time": format_time(upload.finish_time),
        "error_message": upload.error_message,
    }


def build_status_response(upload: Upload | None):
    """Build the response of both status endpoints. Call it while the session is open."""
    if upload is None:
        return jsonify({
            "uid": None,
            "status": "not found",
            "filename": None,
            "timestamp": None,
            "finish_time": None,
            "error_message": None,
            "explanation": None,
        }), 404

    explanation = None
    if upload.status == UploadStatus.DONE:
        explanation = json.loads(upload.output_path.read_text(encoding="utf-8"))
    return jsonify({**describe_upload(upload), "explanation": explanation})


@app.get("/status/<uid>")
def status_by_uid(uid: str):
    """Return the status of the upload with this uid."""
    with Session(engine) as session:
        return build_status_response(find_upload_by_uid(session, uid))


@app.get("/status")
def status_by_email_and_filename():
    """Return the status of a user's latest upload with the given filename."""
    email = request.args.get("email", "").strip()
    filename = request.args.get("filename", "")
    if not email or not filename:
        return jsonify({"error": "both 'email' and 'filename' are required"}), 400
    try:
        # Only a search, so there is no need to check the domain again
        email = normalize_email(email, check_domain=False)
    except ValueError as error:
        return jsonify({"error": f"invalid email: {error}"}), 400

    with Session(engine) as session:
        return build_status_response(find_latest_upload(session, email, filename))


@app.get("/history")
def history():
    """Return all the uploads of a user, newest first, without their explanations.

    An email that never uploaded anything gets an empty list.
    """
    email = request.args.get("email", "").strip()
    if not email:
        return jsonify({"error": "'email' is required"}), 400
    try:
        email = normalize_email(email, check_domain=False)
    except ValueError as error:
        return jsonify({"error": f"invalid email: {error}"}), 400

    with Session(engine) as session:
        uploads = session.scalars(
            select(Upload)
            .join(Upload.user)
            .where(User.email == email)
            .order_by(Upload.upload_time.desc())
        )
        return jsonify([describe_upload(upload) for upload in uploads])
