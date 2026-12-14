# Code layers

How the code is split. Arrows show imports. `main.py` also imports services, `db/` and integrations (arrows left out).

```mermaid
flowchart TB
    main["<b>main.py</b><br/>setup"]
    config["<b>core/config.py</b><br/>settings from config.yaml"]
    api["<b>api/</b><br/>routes, request/response schemas"]
    services["<b>services/</b><br/>business logic, models, rules"]
    db["<b>db/</b><br/>SQLite via SQLAlchemy: setup, rows, queries"]
    integrations["<b>integrations/</b><br/>file system, watcher, system, Ollama, git"]

    main --> config
    main --> api
    api --> services
    services --> db
    services --> integrations
```

## Rules

- **`main.py`**: loads the config, opens the DB, creates the watcher and services, starts and stops the agent (which runs the watcher), builds the app. On `POST /config/reload` it re-reads the config and hands the agent, planner and library writer new `Settings`. `GET /config` compares config.yaml with the config in use.
- **`core/config.py`**: only `main.py` uses it.
- **`api/`**: routes call services. Never touches the DB or integrations.
- **`services/`**: business logic only. Gets the DB, integrations and the settings it needs from `main.py`.
- **`db/`**: Code Kamaji's own storage. Imports no other layer.
- **`integrations/`**: talks to one external system each. Imports no other layer.
- **Checked in CI**: by `lint-imports`.

## Models per layer

Each layer has its own models.

| Layer           | Model              | Shape of                      |
| --------------- | ------------------ | ----------------------------- |
| `api/`          | `ArtifactResponse` | The JSON testers see          |
| `services/`     | `Artifact`         | What the business logic uses  |
| `db/`           | `ArtifactRow`      | How the DB stores it          |

- **Converting**: services turn rows into `Artifact`, the API turns `Artifact` into responses.
- **Why**: DB changes stay in `db/`, internal fields stay out of the JSON.

## What lives where

```
app/
├── main.py                 # setup: config, DB, watcher, services, the API
├── core/
│   ├── config.py           # settings model, loads config.yaml, keeps the config in use
│   └── priority.py         # lowers CPU and disk priority at startup
├── api/
│   ├── deps.py             # Depends functions that hand routes the services
│   ├── errors.py           # turns service errors into HTTP responses, logs refused requests
│   ├── routes/
│   │   ├── artifacts.py    # /artifacts
│   │   ├── config.py       # /config, /config/reload
│   │   ├── events.py       # /events: fake file changes, for testing
│   │   ├── library.py      # /library/plan, /library/runs
│   │   ├── scans.py        # /scans
│   │   ├── system.py       # /system/health, /system/status, /system/start, /system/stop
│   │   └── logs.py         # /logs
│   └── schemas/            # request and response models, one file per resource
│       ├── artifacts.py    # ArtifactResponse
│       ├── explanations.py # ExplanationResponse
│       ├── config.py       # ConfigResponse, ConfigReloadResponse
│       ├── events.py       # fake file changes
│       ├── library.py      # plans and runs
│       ├── paths.py        # FullPath, shared by requests
│       ├── scans.py        # scan requests, ScanRunResponse
│       ├── system.py       # HealthResponse, StatusResponse
│       └── logs.py         # log entries
├── services/
│   ├── models/
│   │   ├── agent.py        # AgentState, AgentStatus
│   │   ├── artifact.py     # Artifact, its kinds and statuses
│   │   ├── explanation.py  # Explanation, Answer, the explainer's status
│   │   ├── family.py       # Family, FamilyMember, FamilyRelation
│   │   ├── library.py      # Unit, Plan, PlannedFile, LibraryRun, the writer's status
│   │   ├── log.py          # LogEntry, LogLevel
│   │   ├── resources.py    # Resources: CPU, memory, disk use
│   │   ├── scan.py         # ScanRun, ScanCounts, its triggers and statuses, FoundFile
│   │   └── settings.py     # Settings: config values the services run with
│   ├── agent.py            # the service loop
│   ├── errors.py           # service errors, e.g. AgentStateError
│   ├── explainer.py        # AI explanations, one file at a time while idle
│   ├── families.py         # finds an artifact's copies and variants
│   ├── library_writer.py   # copies a plan into the library as a git commit, undoes runs
│   ├── planner.py          # library plans: which files go where, and why
│   ├── resources.py        # reads Code Kamaji's CPU, memory and disk use
│   ├── repositories/
│   │   ├── artifacts.py    # ArtifactRepository: saves and loads artifacts, converts rows
│   │   ├── explanations.py # ExplanationRepository, and which files still need one
│   │   ├── library.py      # LibraryRepository: the library's files and manifest
│   │   ├── scan_runs.py    # ScanRunRepository: same for scan runs
│   │   └── times.py        # time format shared by the repositories
│   ├── inbox.py            # scan requests and batches of changed paths
│   ├── jobs.py             # picks what the loop runs next
│   ├── logs.py             # reads the log file for GET /logs
│   ├── scanner.py          # compares the disk with the DB, finds what changed
│   ├── schedule.py         # when the next full scan is due
│   └── rules/
│       ├── scope.py        # should this path be scanned?
│       ├── classify.py     # what kind of file is this?
│       ├── sensitive.py    # may it hold secrets?
│       ├── redact.py       # hides secrets before the AI sees a file
│       ├── explanations.py # which files, prompt, answer checks
│       ├── topics.py       # library topics, plus "other", and choosing one
│       ├── units.py        # projects, and loose code with the files it runs, imports or reads
│       ├── plan.py         # skips copies, places units: copy, update, keep, skip
│       ├── groups.py       # joins linked items into groups
│       ├── library.py      # INDEX.md and commit message text
│       ├── families.py     # fingerprints, duplicate or variant, mainline
│       ├── lifecycle.py    # artifact status changes, see states.md
│       ├── identity.py     # is this the same file as before?
│       └── settings.py     # what did a config reload change?
├── db/
│   ├── database.py         # opens the SQLite file, runs migrations
│   ├── migrations/         # Alembic: one file per DB change
│   ├── rows.py             # row classes, one per table, e.g. ArtifactRow
│   ├── artifacts.py        # artifact queries: get, list, count, upsert
│   ├── explanations.py     # explanation queries, and which files still need one
│   └── scan_runs.py        # scan run queries: get, list, upsert
└── integrations/
    ├── filesystem.py       # walks folders, stats and hashes files
    ├── log_file.py         # JSON Lines log file: writes, rotates, reads
    ├── watcher.py          # OS file events via watchdog
    ├── system.py           # CPU, memory, battery via psutil, for the computer and for us
    ├── library.py          # the library folder: manifest, copies that are never half written
    ├── git.py              # git through its command line: commit, log, revert
    ├── ai/
    │   └── ollama.py       # local AI model over HTTP, can stop mid-answer

tests/
├── core/                   # temp config files
├── services/               # temp SQLite, fake events
├── db/                     # temp SQLite
├── integrations/           # real file system, real watchdog
├── api/                    # FastAPI TestClient
└── demo/                   # runs the demo steps

demo/
├── files/                  # sample files, not our code: lint skips them
├── server.py               # starts the server on a copy of files/
├── client.py               # shared by the steps: API calls and printing
└── step1_scan.py ...       # one script per feature, step1 to step6, calls the API
```

- **`api/routes/` and `api/schemas/`**: one file per resource in each, e.g. `routes/scans.py` and `schemas/scans.py`. Schemas are only the JSON shape.
- **`services/rules/`**: plain functions, no I/O (no disk, DB or network).
- **`db/`**: one query file per table. Query functions use the standard verbs: `get_*` (one row by ID, `None` if missing), `list_*`, `count_*`, `create_*`, `update_*`, `upsert_*` (create or update), `delete_*`.
- **`tests/`**: mirrors the layers, so each folder has one kind of test.
- **File names**: can change. This is not a contract.
