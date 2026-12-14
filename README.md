# Gemini Explainer

A command-line tool that explains PowerPoint presentations slide by slide using Google's Gemini model. It extracts the text of every slide, asks Gemini to explain it to a beginner software developer, and saves all the explanations to a JSON file next to the presentation.

It also runs as a web system (part 2): users upload a presentation over HTTP, a background service explains it, and they check its status to get the result. A small Python client makes this easy to use from Python code.

## Features

- Extracts text from text boxes, tables and grouped shapes, and cleans up odd whitespace.
- Skips slides with no text, while keeping the original slide numbers.
- Sends all slides to Gemini concurrently with `asyncio`, at most 5 requests at a time.
- Times out requests after 60 seconds.
- Retries throttling (429) and temporary server errors: it honors Gemini's suggested `retryDelay`, otherwise it backs off exponentially.
- Logs a failed slide and records the error in the output, without stopping the rest of the run.
- Simple CLI built with `argparse`.

## Project structure

```
explainer/
  __main__.py        entry point: python -m explainer
  cli.py             argparse command-line interface
  pptx_parser.py     extract and clean the text of each slide
  prompt_builder.py  system instruction and per-slide prompt
  gemini_client.py   Gemini API calls: timeout and retries
  pipeline.py        concurrent processing and saving to JSON
  service.py         the Explainer service: processes new uploads in a loop
web_api/
  app.py             Flask Web API: upload and status endpoints
client/
  gemini_explainer_client/
    client.py        ExplainerClient: upload and status over HTTP
    status.py        Status: the parsed status of an upload
    errors.py        ExplainerError and UploadNotFoundError
tests/
  data/demo.pptx     demo presentation used by the tests
  test_system.py     end-to-end tests that call the real Gemini API
  test_units.py      fast tests that do not call the API
data/                created at runtime, not in Git
  uploads/           uploaded files, waiting for the Explainer
  outputs/           explanations, one <uid>.json per upload
  tmp/               uploads while they are being written
logs/                created at runtime, not in Git
  web_api/           web_api.log and the files of the last 5 days
  explainer/         explainer.log and the files of the last 5 days
```

## Installation

Requires Python 3.11 or later (developed with Python 3.12).

```bash
conda create -n gemini-explainer python=3.12 -y
conda activate gemini-explainer
pip install -r requirements.txt
```

## Setup

Create an API key in [Google AI Studio](https://aistudio.google.com/app/apikey) and set it as an environment variable:

```bash
export GEMINI_API_KEY="your-api-key"
```

The key is read from the environment only. It is never written in the code.

## Usage

```bash
python -m explainer tests/data/demo.pptx
```

This creates `tests/data/demo.json`. Options:

| Option | Description |
|---|---|
| `-o PATH`, `--output PATH` | Save the JSON somewhere else |
| `-v`, `--verbose` | Also show the logs of the Gemini SDK and the HTTP client |
| `-h`, `--help` | Show help |

The output is a list with one item per slide that has text. Exactly one of `explanation` and `error` is set:

```json
[
  {
    "slide_number": 2,
    "slide_text": "What is Recursion?\nA function that calls itself\n...",
    "explanation": "Recursion is a programming technique where a function calls itself...",
    "error": null
  }
]
```

## Web system

### Architecture

The system has two independent components that run as separate processes, plus a client:

- **Web API** (`web_api/`) - a Flask app that receives uploads and answers status requests. This is the interface with the world.
- **Explainer** (`explainer/service.py`) - runs forever, finds new uploads, explains them with Gemini and saves the results.
- **Python client** (`client/`) - a convenient way for Python code to talk to the Web API.

The components never import from each other. They communicate only through shared folders:

```
user / client ──HTTP──> Web API ──saves file──> data/uploads/
                           │                          │
                           │                   Explainer scans every 10s
                           │                          │
                           └──reads result──── data/outputs/<uid>.json
```

Both components find `data/` relative to their own source file, so they use the same folders no matter which working directory they are started from.

An upload is saved as `<timestamp>_<uid>_<original filename>`, for example `20261214T114500Z_3f2a...9c_demo.pptx`. The timestamp is in UTC, and the uid is `uuid4().hex` (32 hex characters). Neither contains `_`, so `name.split("_", 2)` always gives back the original name, even if it contains `_` itself.

### Running

Each component runs in its own terminal, from the project folder, with the conda environment active:

```bash
# Terminal 1: the Web API (port 5000 is taken by AirPlay on macOS)
flask --app web_api.app run --port 8000

# Terminal 2: the Explainer (needs GEMINI_API_KEY)
python -m explainer.service
```

Stop each one with Ctrl+C.

### Logs

Both components log to the console and to a file:

- `logs/web_api/web_api.log` - the Web API
- `logs/explainer/explainer.log` - the Explainer

The `logs/` folder is found relative to the source code, like `data/`, and is not in Git. A new file is started every midnight and the files of the last 5 days are kept (`TimedRotatingFileHandler` with `when="midnight"` and `backupCount=5`). Files are written in UTF-8, so Hebrew filenames show correctly.

What is logged:

- **Web API:** every upload (original name, uid and size), rejected uploads (400), and Flask's request lines, such as `"POST /upload HTTP/1.1" 200`. Terminal color codes are removed from the file.
- **Explainer:** when it starts, every upload it processes and finishes (with the processing time and how many slides were explained), and errors - both a failed upload and a failed slide.

Every line about an upload contains its uid, so one upload can be followed through both logs:

```bash
grep 5b4ee481d3944e7fa026a30f372b74a3 logs/*/*.log
```

Run the Web API without `--debug` when you want logs: in debug mode Flask runs two processes (the server and a code-change watcher), and both may open the same log file.

### Web API

**`POST /upload`** - upload a file in the form field `file`.

```bash
curl -F "file=@tests/data/demo.pptx" http://127.0.0.1:8000/upload
```

```json
{"uid": "3f2a9c0d1e2b4c5d8e9f0a1b2c3d4e5f"}
```

If no file is attached, the response is `400` with `{"error": "..."}`.

**`GET /status/<uid>`** - check the status of an upload.

```bash
curl http://127.0.0.1:8000/status/3f2a9c0d1e2b4c5d8e9f0a1b2c3d4e5f
```

Not processed yet (`200`):

```json
{"status": "pending", "filename": "demo.pptx", "timestamp": "2026-12-14T11:45:00+00:00", "explanation": null}
```

Processed (`200`) - `explanation` holds the content of the output JSON, in the format shown in [Usage](#usage):

```json
{"status": "done", "filename": "demo.pptx", "timestamp": "2026-12-14T11:45:00+00:00", "explanation": [{"slide_number": 1, "...": "..."}]}
```

No upload with this uid (`404`):

```json
{"status": "not found", "filename": null, "timestamp": null, "explanation": null}
```

### Python client

From the `client` folder (or with `client` on the Python path):

```python
import time

from gemini_explainer_client import ExplainerClient, UploadNotFoundError

client = ExplainerClient()  # default: http://127.0.0.1:8000
uid = client.upload("../tests/data/demo.pptx")

status = client.status(uid)
while not status.is_done():
    time.sleep(2)
    status = client.status(uid)

print(status.filename, status.timestamp)  # timestamp is a datetime
for slide in status.explanation:
    print(slide["slide_number"], slide["explanation"])
```

- `upload(path)` returns only the uid.
- `status(uid)` returns a `Status` object with `status`, `filename`, `timestamp` (a `datetime`), `explanation`, and the methods `is_done()` and `is_pending()`.
- Errors raise the client's own exceptions, so users don't need to know `requests`:
  - `UploadNotFoundError` - no upload with this uid (the API returned 404).
  - `ExplainerError` - any other failure talking to the API: connection error, timeout or error response. `UploadNotFoundError` is a subclass of it, so `except ExplainerError` catches both.
  - A local file that doesn't exist raises the usual `FileNotFoundError`, since the server isn't involved.
- Every request has a timeout (30 seconds by default), so a stuck server can't block the caller forever.

### Design decisions

**Why upload and status are separate requests.** The simple alternative is one request that uploads the file and waits for the explanation. But Gemini runs on a remote server and explaining a presentation takes seconds to minutes. Every user would hold an open connection the whole time, requests could time out, and with many users at once the server would be stuck waiting. With separate requests the API answers immediately, and the slow work happens in the Explainer, which can be restarted or scaled on its own.

**Why a uid and not the filename.** Filenames aren't unique: many users can upload `lecture1.pptx`, and the same user can upload it twice. A timestamp isn't enough either: two uploads in the same second get the same timestamp (this happened in our own testing). A random uid is unique, and since it can't be guessed, users can't read each other's results by guessing names.

**Why the client returns a `Status` object.** The client is a Python API, not an HTTP API, so it follows Python habits: it returns the uid itself instead of a JSON object, and raises exceptions instead of returning error codes. A `Status` object gives named attributes instead of dictionary keys, parses the timestamp into a `datetime` once, and `is_done()` answers the first thing anyone wants to know without comparing strings.

**No half-written files.** Both sides write to a temporary name first and rename the file only when it is complete (`Path.replace` is atomic within the same filesystem):

- The Web API saves uploads to `data/tmp/` and then moves them into `data/uploads/`, so the Explainer never reads a partial presentation. The temp folder is outside `uploads/`, so the status lookup can't find a file that is still being written.
- The Explainer writes `<uid>.json.tmp` and then renames it to `<uid>.json`, so the API never reads partial JSON.

**Processing only new files.** An upload is new if `data/outputs/<uid>.json` doesn't exist. No separate list of processed files is needed, and the same check tells the API whether the status is `done`.

**Failed uploads.** If processing a file raises an error (for example, it isn't a real presentation), the Explainer logs it and skips that upload until the service is restarted. It never retries it every 10 seconds, and it never stops processing other files. A restart gives it one more chance, which helps when the failure was temporary. Errors of single slides (for example, Gemini quota) don't fail the upload: they are recorded per slide in the output, as in part 1.

**Safe input.** The uid from the URL is checked against `[0-9a-f]{32}` before it is used in a glob pattern, so a request like `/status/*` can't match other users' files. The original filename keeps only its last part (`Path(name).name`), which removes paths like `../../`. Flask's `secure_filename` isn't used because it deletes non-ASCII characters, so Hebrew filenames would be lost.

## Running the tests

```bash
python -m pytest -v
```

There are two system tests, and both call the real Gemini API, so they are skipped when `GEMINI_API_KEY` is not set. The unit tests always run.

- `test_creates_json_for_demo_presentation` runs the CLI on `tests/data/demo.pptx` and checks the JSON it creates.
- `test_web_system_explains_an_uploaded_presentation` starts the Web API (on port 8001, so it doesn't clash with a server on 8000) and the Explainer as separate processes, uploads the demo with the client, checks that it is `pending` right away, and polls until it is `done` with valid explanations. Both processes are always stopped at the end, even if the test fails.

Stop any Web API or Explainer you started by hand before running the tests. `pytest.ini` adds `client/` to the Python path, so the tests can import the client.

## Configuration

These constants can be changed in the code:

| Constant | File | Default |
|---|---|---|
| `MODEL_NAME` | `gemini_client.py` | `gemini-3.5-flash-lite` |
| `REQUEST_TIMEOUT_SECONDS` | `gemini_client.py` | 60 |
| `MAX_ATTEMPTS` | `gemini_client.py` | 6 |
| `MAX_CONCURRENT_REQUESTS` | `pipeline.py` | 5 |
| `SLEEP_SECONDS` | `explainer/service.py` | 10 |
| `DEFAULT_BASE_URL` | `client/.../client.py` | `http://127.0.0.1:8000` |
| `DEFAULT_TIMEOUT_SECONDS` | `client/.../client.py` | 30 |

## Note

The assignment mentions the `google-generativeai` package, but it is deprecated. This project uses `google-genai`, Google's current official SDK, which also supports async calls.

## Git workflow

- `main` holds only the project skeleton.
- `explainer-0` is the branch of this stage of the assignment.
- Every feature was developed in its own branch off `explainer-0` and merged back with `--no-ff`, so each feature shows up as a separate branch in the history: `feature/pptx-parsing`, `feature/gemini-client`, `refactor/prompt-builder`, `feature/async`, `feature/error-handling`, `feature/cli`, `fix/retry-delay-cap`, `feature/system-test` and `docs/readme`.
- `explainer-1` is the branch of part 2 (the web system), branched from `explainer-0`. Its features: `feature/project-setup`, `feature/web-api-upload`, `feature/web-api-status`, `feature/explainer-service`, `fix/atomic-upload`, `feature/python-client`, `feature/system-test-e2e`, `docs/readme-web-system`, `feature/logging` and `docs/readme-logging`.
