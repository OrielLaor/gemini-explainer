# Gemini Explainer

A command-line tool that explains PowerPoint presentations slide by slide using Google's Gemini model. It extracts the text of every slide, asks Gemini to explain it to a beginner software developer, and saves all the explanations to a JSON file next to the presentation.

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
tests/
  data/demo.pptx     demo presentation used by the tests
  test_system.py     end-to-end test that calls the real Gemini API
  test_units.py      fast tests that do not call the API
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

## Running the tests

```bash
python -m pytest -v
```

The system test runs the script on `tests/data/demo.pptx` and checks that the JSON is created. It calls the real Gemini API, so it is skipped when `GEMINI_API_KEY` is not set. The unit tests always run.

## Configuration

These constants can be changed in the code:

| Constant | File | Default |
|---|---|---|
| `MODEL_NAME` | `gemini_client.py` | `gemini-3.5-flash-lite` |
| `REQUEST_TIMEOUT_SECONDS` | `gemini_client.py` | 60 |
| `MAX_ATTEMPTS` | `gemini_client.py` | 6 |
| `MAX_CONCURRENT_REQUESTS` | `pipeline.py` | 5 |

## Note

The assignment mentions the `google-generativeai` package, but it is deprecated. This project uses `google-genai`, Google's current official SDK, which also supports async calls.

## Git workflow

- `main` holds only the project skeleton.
- `explainer-0` is the branch of this stage of the assignment.
- Every feature was developed in its own branch off `explainer-0` and merged back with `--no-ff`, so each feature shows up as a separate branch in the history: `feature/pptx-parsing`, `feature/gemini-client`, `refactor/prompt-builder`, `feature/async`, `feature/error-handling`, `feature/cli`, `fix/retry-delay-cap`, `feature/system-test` and `docs/readme`.
