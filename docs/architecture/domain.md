# Domain model

Core concepts and how they relate. Fields only, no methods.

```mermaid
classDiagram
    direction LR

    class WatchedRoot {
        path
        available
    }

    class Artifact {
        id
        relative_path
        hash
        size
        modified_at
        fingerprint
        kind
        language
        confidence
        reasons
        sensitive_reason
        classifier_version
        status
        status_changed_at
        first_seen
        error
    }

    class Family {
        members
    }

    class FamilyRelation {
        <<enumeration>>
        mainline
        duplicate
        variant
    }

    class Explanation {
        hash
        model
        prompt_version
        summary
        usage
        inputs
        outputs
        topic
        evidence
        error
    }

    class ScanRun {
        id
        trigger
        status
        started_at
        finished_at
        created
        modified
        moved
        deleted
        skipped
        error
    }

    class ArtifactKind {
        <<enumeration>>
        script
        wrapper
        source
        binary
        config
        data
        documentation
        unknown
    }

    class ArtifactStatus {
        <<enumeration>>
        active
        missing
        untracked
        deleted
    }

    class ScanTrigger {
        <<enumeration>>
        startup
        scheduled
        manual
        config_changed
    }

    class ScanStatus {
        <<enumeration>>
        running
        completed
        failed
        interrupted
    }

    WatchedRoot "1" --> "*" Artifact : contains
    Family "*" --> "1..*" Artifact : groups
    Family --> FamilyRelation
    Artifact "*" --> "0..1" Explanation : same hash
    Artifact --> ArtifactKind
    Artifact --> ArtifactStatus
    ScanRun --> ScanTrigger
    ScanRun --> ScanStatus

    style Artifact opacity:1,stroke-width:3px
    style ScanRun opacity:1,stroke-width:3px
```

| Concept     | What it is                                                                  |
| ----------- | --------------------------------------------------------------------------- |
| WatchedRoot | Folder from `config.yaml`, and whether it's reachable                       |
| Artifact    | One tracked file. Keeps its `id` through edits and renames                  |
| Family      | Copies of the same file: one mainline (main version) + duplicates, variants |
| Explanation | What a local AI says a script does. One per content, so copies share it     |
| ScanRun     | One full or requested scan: trigger, outcome, timing, change counts         |

## Fields

- **`WatchedRoot.path` + `relative_path`**: the artifact's full location.
- **`id`**: not derived from the path, so it survives renames.
- **`hash`**: content fingerprint. `None` for files over the size limit.
- **`fingerprint`**: a simhash of the first 8 KB's lines. Similar files get similar fingerprints. `None` for binary files.
- **`size` + `modified_at`**: if both are unchanged, the file isn't hashed again.
- **`kind`**: what the file is (`ArtifactKind`).
  - **`script`**: code you run directly, e.g. `backup.py`, `deploy.sh`.
  - **`wrapper`**: a small script that runs another program, e.g. `run_backup.bat`.
  - **`source`**: code that's part of a bigger program, imported or compiled, e.g. `models.py`, `User.java`.
  - **`binary`**: a compiled program, e.g. `.exe`, `.jar`.
  - **`config`**: settings files, e.g. `.yaml`, `.ini`, `package.json`.
  - **`data`**: input or output files, e.g. `.csv`, `.json`.
  - **`documentation`**: notes and READMEs, e.g. `README.md`.
  - **`unknown`**: anything Code Kamaji can't classify yet.
- **`language`**: for code, e.g. `Python`. `None` otherwise.
- **`confidence` + `reasons`**: how sure the rules are (0 to 1) and why, e.g. `extension .py`, `has a main entry point`.
- **`sensitive_reason`**: why the file may hold secrets, e.g. `secret file name`. `None` if it doesn't. Sensitive files are never copied to the library or sent to AI. Config files are sensitive by default.
- **`classifier_version`**: version of the rules that set `kind`. Better rules only redo older results.
- **`status`**: see [states](states.md).
- **`Artifact.error`**: the current problem reading the file, e.g. permission denied. `None` if there is none. Not a state.
- **`Explanation`**: keyed by `hash`, `model` and `prompt_version`, so an edit, a new model or new topics get a new one.
  - **`evidence`**: line numbers that back the answer. Each must be a line the model was shown.
  - **`error`**: why the answer failed the checks. `None` if it passed. A failed one isn't retried: same input, same answer.
- **`ScanRun.trigger`**: why a scan ran (`ScanTrigger`).
  - **`startup`**: every time Code Kamaji starts.
  - **`scheduled`**: every `full_scan_interval_days`.
  - **`manual`**: `POST /scans`.
  - **`config_changed`**: `POST /config/reload` added a watched folder (scans just that folder) or changed `ignore` or `deny_paths` (full scan).

## Rules

- **Family**: found on request from the DB, never saved, so it can't go stale. Only active artifacts join.
  - **`duplicate`**: same `hash` as the mainline, whatever its name.
  - **`variant`**: same name and kind, `fingerprint` at most 10 bits apart, e.g. an edited copy.
  - **`mainline`**: the newest `modified_at`, likely the copy in use.
  - Members link through each other, e.g. a variant of a renamed copy joins too.

## Not in the model

- **Inbox items** (scan requests, event batches): short-lived, never saved.
- **Old file versions**: kept by git in the organized library (later).
- **Project** (later): files that work together, e.g. a repo. Groups artifacts, since a family's copies can span projects.
