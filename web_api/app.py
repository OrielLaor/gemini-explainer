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
from db.models import Upload, User
from db.paths import OUTPUTS_DIR, UPLOADS_DIR

# Log files: logs/web_api/web_api.log, a new file every midnight, 5 old days kept.
LOGS_DIR = Path(__file__).resolve().parent.parent / "logs" / "web_api"
LOG_FILE = LOGS_DIR / "web_api.log"
LOG_BACKUP_DAYS = 5
LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"

# Werkzeug colors some request lines (e.g. 404) with ANSI escape codes,
# which are noise in a file.
ANSI_ESCAPE = re.compile(r"\x1b\[[0-9;]*m")

# Upload filename format: <timestamp>_<uid>_<original filename>
# The timestamp and the uid never contain the separator, so the name can be
# split back with name.split(SEPARATOR, 2) even if the original name contains it.
SEPARATOR = "_"
TIMESTAMP_FORMAT = "%Y%m%dT%H%M%SZ"  # UTC, e.g. 20261214T114500Z

# A valid uid is uuid4().hex: exactly 32 lowercase hex characters.
# Checked before the uid goes into a glob pattern, so "*" or "?" can't match other files.
UID_PATTERN = re.compile(r"[0-9a-f]{32}")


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


def parse_upload_filename(filename: str) -> tuple[datetime, str, str]:
    """Split an upload filename back into (timestamp in UTC, uid, original name)."""
    timestamp_text, uid, original_name = filename.split(SEPARATOR, 2)
    timestamp = datetime.strptime(timestamp_text, TIMESTAMP_FORMAT).replace(tzinfo=timezone.utc)
    return timestamp, uid, original_name


def find_upload(uid: str) -> Path | None:
    """Return the uploaded file with the given uid, or None if there is none."""
    if not UID_PATTERN.fullmatch(uid):
        return None
    matches = sorted(UPLOADS_DIR.glob(f"*{SEPARATOR}{uid}{SEPARATOR}*"))
    return matches[0] if matches else None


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


@app.get("/status/<uid>")
def status(uid: str):
    """Return the status of an upload, with its explanation once it is processed."""
    upload_path = find_upload(uid)
    if upload_path is None:
        return jsonify({
            "status": "not found",
            "filename": None,
            "timestamp": None,
            "explanation": None,
        }), 404

    timestamp, _, original_name = parse_upload_filename(upload_path.name)
    output_path = OUTPUTS_DIR / f"{uid}.json"
    if output_path.exists():
        upload_status = "done"
        explanation = json.loads(output_path.read_text(encoding="utf-8"))
    else:
        upload_status = "pending"
        explanation = None

    return jsonify({
        "status": upload_status,
        "filename": original_name,
        "timestamp": timestamp.isoformat(),
        "explanation": explanation,
    })
