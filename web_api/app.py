"""Web API of the gemini-explainer system.

Receives presentation uploads and saves them into the shared uploads folder,
where the Explainer picks them up and writes its results into the outputs folder.
"""
import uuid
from datetime import datetime, timezone
from pathlib import Path

from flask import Flask, jsonify, request

# Shared folders - the interface with the Explainer: <repo root>/data/{uploads,outputs}
# Resolved relative to this file, so it works from any working directory.
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
UPLOADS_DIR = DATA_DIR / "uploads"
OUTPUTS_DIR = DATA_DIR / "outputs"

# Upload filename format: <timestamp>_<uid>_<original filename>
# The timestamp and the uid never contain the separator, so the name can be
# split back with name.split(SEPARATOR, 2) even if the original name contains it.
SEPARATOR = "_"
TIMESTAMP_FORMAT = "%Y%m%dT%H%M%SZ"  # UTC, e.g. 20261214T114500Z

app = Flask(__name__)

UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)


def build_upload_filename(original_name: str, timestamp: datetime, uid: str) -> str:
    """Build the name an upload is saved under in the uploads folder."""
    return SEPARATOR.join([timestamp.strftime(TIMESTAMP_FORMAT), uid, original_name])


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
    file.save(UPLOADS_DIR / build_upload_filename(original_name, timestamp, uid))

    return jsonify({"uid": uid})
