# Code Kamaji

A local background agent that finds and organizes scripts and other code artifacts, controlled through a REST API.

- **Finds**: watches your folders and keeps a DB of every file, through edits, moves and deletes
- **Classifies**: script, wrapper, source, config, data and more, with the language and why
- **Flags secrets**: `.env`, keys and passwords are marked sensitive
- **Groups copies**: exact copies and edited copies of a file form a family, with one mainline
- **Explains scripts** (optional): a local AI model says what each script does, only while your computer is idle
- **Builds a library**: copies your code into one folder sorted by topic, with projects kept whole and duplicates skipped. You review a plan first, every run is a git commit you can undo, and your own files are never changed

## Stack

| Tool       | Role                                                                         |
| ---------- | ---------------------------------------------------------------------------- |
| uv         | Package manager that handles Python, dependencies and `.venv/`               |
| Python     | Programming language the project is written in                               |
| FastAPI    | Web framework that defines the REST API (maps URLs to Python functions)      |
| Uvicorn    | Web server that runs the API locally (receives requests at `localhost:8000`) |
| SQLAlchemy | Talks to the SQLite DB: each Python row class is one table                   |

## Docs

- **[System context](docs/architecture/context.md)**: who uses Code Kamaji and what it talks to
- **[Data flow](docs/architecture/data-flow.md)**: how file changes become saved artifacts
- **[State machines](docs/architecture/states.md)**: service, artifact and scan states
- **[Domain model](docs/architecture/domain.md)**: the core concepts and their fields
- **[Code layers](docs/architecture/layers.md)**: folders, imports and where code goes
- **[Edge cases](docs/edge-cases.md)**: tricky situations to check new code against
- **[File indexers](docs/research/file-indexers.md)**: how real indexers work, and what we borrow
- **[TODO](docs/todo.md)**: known gaps and ideas for later

## Setup

**1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/)**, then restart your terminal so `uv` is on your PATH:

```bash
# Windows
winget install --id=astral-sh.uv -e

# macOS/Linux
curl -LsSf https://astral.sh/uv/install.sh | sh
```

**2. Get the code and install everything else:**

```bash
git clone https://github.com/ym-liu/code-steward-agent.git
cd code-steward-agent
uv sync
uv run pre-commit install
```

- `uv sync`: installs Python 3.12 if missing, then the exact dependency versions from `uv.lock` into `.venv/`
- `pre-commit install`: runs ruff and basic file checks on every `git commit`

**3. Create your config:**

```bash
cp config.example.yaml config.yaml
```

Then set `watched_folders` to the folders you want scanned. To apply later edits without a restart, call `POST /config/reload`. `GET /config` shows the config in use and which edits still wait for a reload or a restart.

**4. First run:**

1. [Start the server](#run), then open http://localhost:8000/docs to call the API from your browser
2. `GET /system/status`: wait until `last_scan` is filled in. A big folder can take a while
3. `GET /artifacts`: see what it found
4. [Build the library](#library): plan, review, then copy

## Demo

See Code Kamaji work on a small set of files in [`demo/files/`](demo/files), without a config. Use two terminals.

**Terminal 1**: start the server and keep its logs visible. Each start resets `~/code-kamaji-demo`, except for the AI's answers. Open that folder to watch the files change:

```bash
uv run python -m demo.server
```

**Terminal 2**: run the steps in order. Steps 2, 3 and 5 wait for Enter before each action:

```bash
uv run python -m demo.step1_scan
uv run python -m demo.step2_files
uv run python -m demo.step3_watch
uv run python -m demo.step4_explain
uv run python -m demo.step5_library
uv run python -m demo.step6_logs
```

- **1, scan**: is it running, and what did the startup scan find
- **2, files**: kinds, sensitive files and a family of copies
- **3, watch**: create, edit, rename and delete a file, and see it noticed
- **4, explain**: what the local AI says a script does. Needs the [AI setup](#ai-explanations-optional), skipped without it. The first answers take a few minutes, so start the server early once
- **5, library**: plan, copy, update and undo, and whether the AI or keywords picked each topic. Needs [git](https://git-scm.com/downloads)
- **6, logs**: everything it did

## AI explanations (optional)

Code Kamaji can ask a model on your own computer what each script and wrapper does. Nothing leaves your computer.

1. Install [Ollama](https://ollama.com), then pull the model: `ollama pull qwen3.5:4b-q4_K_M` (3 GB)
2. Set `ai: {enabled: true}` in `config.yaml`, then `POST /config/reload`

- **Speed**: about 30 seconds per script on a laptop CPU. Copies are explained once.
- **Memory**: needs about 4.6 GB free to load the model, and waits until there is.
- **Your computer stays usable**: it only starts while CPU use is under `max_cpu_percent`, never on battery, and uses half the cores at most. If you get busy mid-answer, it stops and tries again later.
- **Progress**: `ai` in `/system/status`. Read one with `GET /artifacts/{id}/explanation`, ask for a new one with `POST` on the same path.

## Library

Copies of your code, sorted into topic folders in `library_path` (default `~/code-kamaji-library`), a git repo. Needs [git](https://git-scm.com/downloads).

1. `POST /library/plan`, then review `GET /library/plan`: where each file would go, or why it's skipped
2. `POST /library/runs` with the plan's `id`: copies the files as one commit. Follow it on `GET /library/runs`
3. Changed your mind? `POST /library/runs/{commit}/undo`. Refused while you have edits in the library that aren't committed

- **Never touches your files**: it only reads them, and only writes inside the library. The library is never scanned.
- **Safe to edit**: a library copy you changed is never overwritten. Files that changed since the plan are skipped.
- **Topics**: a fixed list, set by `topics` in `config.yaml`. The AI picks one if it's on, otherwise the `hints` words in names and code do. `INDEX.md` lists every copy.

## Run

Start the server:

```bash
uv run uvicorn app.main:create_app --factory --reload
```

- `uv run`: runs the command inside `.venv/`, no activation needed
- `app.main:create_app --factory`: builds the app with `create_app()` in `app/main.py`, which loads `config.yaml`
- `--reload`: restarts the server when code changes

Then open:

- http://localhost:8000/system/health: checks the API is up
- http://localhost:8000/system/status: is the agent running, the scan running now and the last one, and what it uses: CPU, memory, disk
- http://localhost:8000/artifacts: the files Code Kamaji tracks, with filters, e.g. `?kind=script&sensitive=false`
- http://localhost:8000/artifacts/{id}: one file and its family (copies and edited copies)
- http://localhost:8000/library/plan: where each file would go in the library, after `POST /library/plan`
- http://localhost:8000/library/runs: library runs, newest first
- http://localhost:8000/logs: what Code Kamaji did or refused, newest first (also in `~/.code-kamaji/kamaji.log`)
- http://localhost:8000/docs: interactive docs to try every endpoint

## Test

Run the tests:

```bash
uv run pytest
```

## Lint

Check and format the code:

```bash
uv run ruff check --fix .
uv run ruff format .
uv run ty check
uv run lint-imports
```

- `ruff check`: finds bugs, unused imports and style problems (`--fix` fixes the easy ones)
- `ruff format`: rewrites the code in a consistent style
- `ty check`: checks types, e.g. passing a `str` where a `Path` is expected
- `lint-imports`: checks the [layer rules](docs/architecture/layers.md), e.g. `api/` never imports `db/`

Ruff and ty also run on every commit, and all four run in CI on Windows and Linux, on every branch. To run all pre-commit hooks on the whole repo:

```bash
uv run pre-commit run --all-files
```

## Dependencies

Add or remove a package:

```bash
uv add <package>
uv remove <package>
```

- `pyproject.toml`: lists your direct dependencies
- `uv.lock`: pins the exact versions of everything

Both commands update both files. Commit them together, and run `uv sync` after pulling someone else's dependency changes.

## DB changes

After changing `app/db/rows.py`, add a migration:

```bash
uv run alembic upgrade head
uv run alembic revision --autogenerate -m "add <column>"
```

- `upgrade head`: brings a scratch DB (`migrations-scratch.sqlite3`) up to date, so Alembic only writes the difference
- Check the new file in `app/db/migrations/versions/` before committing
- Code Kamaji runs new migrations at startup, so existing DBs keep their data
