"""Explainer service: explains presentations dropped into the shared uploads folder.

Run with: python -m explainer.service

Every few seconds it scans data/uploads, explains each upload that has no
output yet, and saves the result as data/outputs/<uid>.json.
"""

import logging
import sys
import time
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path

from explainer.gemini_client import MissingApiKeyError, create_client
from explainer.pipeline import explain_presentation

# Shared folders - the interface with the Web API: <repo root>/data/{uploads,outputs}
# Resolved relative to this file, so it works from any working directory.
# Defined here again on purpose: the components never import from each other.
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
UPLOADS_DIR = DATA_DIR / "uploads"
OUTPUTS_DIR = DATA_DIR / "outputs"

# Upload filename format, set by the Web API: <timestamp>_<uid>_<original filename>
SEPARATOR = "_"

SLEEP_SECONDS = 10

# Log files: logs/explainer/explainer.log, a new file every midnight, 5 old days kept.
LOGS_DIR = Path(__file__).resolve().parent.parent / "logs" / "explainer"
LOG_FILE = LOGS_DIR / "explainer.log"
LOG_BACKUP_DAYS = 5
LOG_FORMAT = "%(asctime)s %(levelname)s: %(message)s"

# Named explicitly: under "python -m" __name__ would be "__main__"
logger = logging.getLogger("explainer.service")


def parse_upload_filename(filename: str) -> tuple[str, str] | None:
    """Return (uid, original name) of an upload, or None if the name isn't in the format."""
    parts = filename.split(SEPARATOR, 2)
    if len(parts) != 3:
        return None
    _, uid, original_name = parts
    return uid, original_name


def output_path_for_uid(uid: str) -> Path:
    """Return where the explanation of an upload is saved (the Web API looks there)."""
    return OUTPUTS_DIR / f"{uid}.json"


def find_new_uploads(failed_uids: set[str]) -> list[tuple[Path, str, str]]:
    """Return (path, uid, original name) of every upload that still needs processing.

    An upload is new if it has no output file yet. Uploads that already failed
    in this run are skipped, so a broken file isn't retried every iteration.
    Sorted by name, which starts with the timestamp, so the oldest goes first.
    """
    new_uploads = []
    for path in sorted(UPLOADS_DIR.iterdir()):
        if not path.is_file() or path.name.startswith("."):  # e.g. macOS .DS_Store
            continue
        parsed = parse_upload_filename(path.name)
        if parsed is None:
            continue
        uid, original_name = parsed
        if uid in failed_uids or output_path_for_uid(uid).exists():
            continue
        new_uploads.append((path, uid, original_name))
    return new_uploads


def process_upload(path: Path, uid: str, original_name: str) -> None:
    """Explain one upload and save its output.

    The JSON is written to a temporary name first and renamed only when complete,
    so the Web API never reads a half-written <uid>.json.
    """
    logger.info("Processing %s (uid %s)", original_name, uid)
    started = time.monotonic()

    output_path = output_path_for_uid(uid)
    temp_path = output_path.with_name(f"{uid}.json.tmp")
    try:
        explain_presentation(path, temp_path)
        temp_path.replace(output_path)
    finally:
        temp_path.unlink(missing_ok=True)

    logger.info(
        "Done %s (uid %s) in %.1fs -> %s",
        original_name, uid, time.monotonic() - started, output_path.name,
    )


def run_iteration(failed_uids: set[str]) -> None:
    """Process every new upload once. A failing upload never stops the others."""
    for path, uid, original_name in find_new_uploads(failed_uids):
        try:
            process_upload(path, uid, original_name)
        except Exception as error:  # noqa: BLE001 - one bad file must not stop the service
            failed_uids.add(uid)
            logger.error(
                "Failed %s (uid %s): %s: %s - skipped until the service restarts",
                original_name, uid, type(error).__name__, error,
            )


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
    logger.info("Watching %s every %ds", UPLOADS_DIR, SLEEP_SECONDS)

    failed_uids: set[str] = set()
    try:
        while True:
            run_iteration(failed_uids)
            time.sleep(SLEEP_SECONDS)
    except KeyboardInterrupt:
        logger.info("Stopped")


if __name__ == "__main__":
    main()
