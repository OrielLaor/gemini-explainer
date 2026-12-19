# Gemini Explainer

Explains PowerPoint presentations slide by slide, using Google's Gemini model.

It works in two ways:

- **Command line:** explain one `.pptx` file and save the result as JSON.
- **Web system:** upload files over HTTP, a background service explains them, and you check the status to get the result. Users and uploads are saved in an SQLite database.

## Project structure

```
explainer/   reads the slides and calls Gemini (cli.py: command line, service.py: background service)
web_api/     Flask API (app.py) and email validation (emails.py)
db/          SQLAlchemy classes (models.py), connection (engine.py) and setup (init_db.py)
client/      Python client for the API
tests/       automatic tests
data/        uploaded files and explanations (created when running, not in Git)
logs/        log files of the last 5 days (created when running, not in Git)
```

## Installation

Requires Python 3.11 or later.

```bash
conda create -n gemini-explainer python=3.12 -y
conda activate gemini-explainer
pip install -r requirements.txt
export GEMINI_API_KEY="your-api-key"
python -m db.init_db
```

Get a key from [Google AI Studio](https://aistudio.google.com/app/apikey). The last command creates the database. After a change in `db/models.py`, delete `db/gemini_explainer.db` and run it again.

## Command line

```bash
python -m explainer tests/data/demo.pptx
```

This creates `tests/data/demo.json`, with one item per slide that has text:

```json
[{"slide_number": 2, "slide_text": "What is Recursion?...", "explanation": "Recursion is...", "error": null}]
```

Use `-o PATH` to save it somewhere else, and `-h` for help.

## Web system

Run each part in its own terminal, and stop it with Ctrl+C.

Terminal 1, the Web API:

```bash
flask --app web_api.app run --port 8000
```

Terminal 2, the Explainer:

```bash
python -m explainer.service
```

### How it works

1. The Web API saves the file in `data/uploads/` and adds the upload to the DB as `pending`.
2. The Explainer checks the DB every 10 seconds, explains each pending upload and saves the result in `data/outputs/`.
3. The Web API reads the status from the DB, and the explanation from the output file.

The Web API and the Explainer don't import from each other. They share only the `db` package and the `data` folder.

### API

| Request | What it does |
|---|---|
| `POST /upload` | Uploads a `file`, with an optional `email`. Returns a `uid` |
| `GET /status/<uid>` | Status of one upload |
| `GET /status?email=...&filename=...` | Status of the user's latest upload with this name |
| `GET /history?email=...` | All the user's uploads, newest first, without explanations |

```bash
curl -F "file=@tests/data/demo.pptx" -F "email=dana@gmail.com" http://127.0.0.1:8000/upload
```

A status looks like this:

```json
{
  "uid": "3f2a9c0d1e2b4c5d8e9f0a1b2c3d4e5f",
  "status": "done",
  "filename": "demo.pptx",
  "timestamp": "2026-12-19T11:45:00+00:00",
  "finish_time": "2026-12-19T11:45:12+00:00",
  "error_message": null,
  "explanation": [{"slide_number": 1, "...": "..."}]
}
```

Errors: `400` for a missing file, a missing parameter or a bad email, and `404` if the upload doesn't exist.

### Python client

Run from the `client` folder:

```python
import time

from gemini_explainer_client import ExplainerClient

client = ExplainerClient()
uid = client.upload("../tests/data/demo.pptx", email="dana@gmail.com")

status = client.status(uid)
while status.is_pending() or status.is_processing():
    time.sleep(2)
    status = client.status(uid)

print(status.error_message if status.is_failed() else status.explanation)
```

There are also `status_by_filename(email, filename)` and `history(email)`. Problems raise `ExplainerError`, or `UploadNotFoundError` if the upload doesn't exist.

## Database

- **users:** `id`, `email` (unique)
- **uploads:** `id`, `uid` (unique), `filename`, `upload_time`, `finish_time`, `status`, `error_message`, `user_id`

`finish_time`, `error_message` and `user_id` can be empty. Deleting a user also deletes their uploads from the DB.

| Status | Meaning |
|---|---|
| `pending` | Waiting for the Explainer |
| `processing` | The Explainer is working on it |
| `done` | The explanation is ready |
| `failed` | Something went wrong, see `error_message` |

## Design decisions

- **Upload and status are separate requests**, because Gemini can take minutes and the user shouldn't wait with an open connection.
- **Email is optional**, so anyone can try the system. Without an email, the uid is the only way to find the upload.
- **The file is saved before the DB commit**, so the Explainer never finds an upload with a missing or partial file.
- **`finish_time` is also set when an upload fails**, because it means the work ended, not that it succeeded.
- **A failed upload is not tried again**, because a broken file will fail again. After a temporary problem, the user needs to upload again.
- **An upload stuck in `processing` is tried again** when the Explainer starts, because it was stopped in the middle and didn't fail.
- **Emails are saved in lowercase**, so `Dana@Gmail.com` and `dana@gmail.com` are the same user.

## Limitations

- There is no login: anyone who knows an email can see its history and explanations.
- Only the domain of an email is checked, not whether the mailbox exists.
- An upload can be `done` even if some slides failed, for example when the Gemini quota ran out. The error is saved in the `error` field of that slide. `failed` means that the whole file couldn't be processed.
- Only one Explainer can run at a time. A second one would restart uploads that the first is working on.

## Tests

```bash
python -m pytest -v
```

Most tests are fast and use a temporary DB. The two system tests call the real Gemini, so they are skipped if `GEMINI_API_KEY` is not set. Stop the Web API and the Explainer before running the tests.

## Settings

| Constant | File | Default |
|---|---|---|
| `MODEL_NAME` | `explainer/gemini_client.py` | `gemini-3.5-flash-lite` |
| `MAX_CONCURRENT_REQUESTS` | `explainer/pipeline.py` | 5 |
| `SLEEP_SECONDS` | `explainer/service.py` | 10 |
| `DB_PATH` | `db/engine.py` | `db/gemini_explainer.db` |
| `CHECK_DOMAIN` | `web_api/emails.py` | `True` |

## Git branches

Each part of the project has its own branch: `explainer-0` (command line), `explainer-1` (web system) and `explainer-2` (database). Every feature was developed in a separate branch and merged with `--no-ff`.

The project uses the `google-genai` package, because `google-generativeai` is deprecated.
