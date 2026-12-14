"""Web API of the gemini-explainer system.

Receives presentation uploads and saves them into the shared uploads folder,
where the Explainer picks them up and writes its results into the outputs folder.
"""
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

from flask import Flask, jsonify, request

# Shared folders - the interface with the Explainer: <repo root>/data/{uploads,outputs}
# Resolved relative to this file, so it works from any working directory.
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
UPLOADS_DIR = DATA_DIR / "uploads"
OUTPUTS_DIR = DATA_DIR / "outputs"
# Uploads are written here first and moved into UPLOADS_DIR only when complete,
# so the Explainer never reads a half-written file. Kept outside UPLOADS_DIR so
# find_upload's glob can't match it, and inside DATA_DIR so the move is atomic
# (Path.replace is atomic only within the same filesystem).
TMP_DIR = DATA_DIR / "tmp"

# Upload filename format: <timestamp>_<uid>_<original filename>
# The timestamp and the uid never contain the separator, so the name can be
# split back with name.split(SEPARATOR, 2) even if the original name contains it.
SEPARATOR = "_"
TIMESTAMP_FORMAT = "%Y%m%dT%H%M%SZ"  # UTC, e.g. 20261214T114500Z

# A valid uid is uuid4().hex: exactly 32 lowercase hex characters.
# Checked before the uid goes into a glob pattern, so "*" or "?" can't match other files.
UID_PATTERN = re.compile(r"[0-9a-f]{32}")

app = Flask(__name__)

UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
TMP_DIR.mkdir(parents=True, exist_ok=True)


def build_upload_filename(original_name: str, timestamp: datetime, uid: str) -> str:
    """Build the name an upload is saved under in the uploads folder."""
    return SEPARATOR.join([timestamp.strftime(TIMESTAMP_FORMAT), uid, original_name])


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


@app.post("/upload")
def upload():
    """Save an attached file into the uploads folder and return its uid."""
    file = request.files.get("file")
    # Path(...).name drops any directory part (e.g. "../../x") but keeps Hebrew names
    original_name = Path(file.filename).name if file and file.filename else ""
    if not original_name:
        return jsonify({"error": "no file attached in field 'file'"}), 400

    uid = uuid.uuid4().hex
    timestamp = datetime.now(timezone.utc)
    filename = build_upload_filename(original_name, timestamp, uid)
    temp_path = TMP_DIR / filename
    try:
        file.save(temp_path)
        temp_path.replace(UPLOADS_DIR / filename)
    finally:
        temp_path.unlink(missing_ok=True)  # only left behind if saving failed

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
