# Domain model

Core concepts and how they relate.

| Concept     | What it is                                                                  |
| ----------- | --------------------------------------------------------------------------- |
| WatchedRoot | Folder from `config.yaml`, and whether it's reachable                       |
| Artifact    | One tracked file. Keeps its `id` through edits and renames                  |
| Family      | Copies of the same file: one mainline (main version) + duplicates, variants |
| Explanation | What a local AI says a file does. One per content, so copies share it       |
| Unit        | Files copied together: a project, or loose code with what it runs or reads  |
| PlannedFile | Where a file would go in the library, and whether to copy it                |
| ScanRun     | One full or requested scan: trigger, outcome, timing, change counts         |

The diagram shows fields only, no methods.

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
        file_id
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

    class Unit {
        kind
        name
        folder
        members
    }

    class PlannedFile {
        source
        action
        reason
        target
        topic
        topic_source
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
        notebook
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
        folder_returned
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
    Unit "*" --> "1..*" Artifact : copied together
    PlannedFile "*" --> "1" Artifact : plans
    Artifact --> ArtifactKind
    Artifact --> ArtifactStatus
    ScanRun --> ScanTrigger
    ScanRun --> ScanStatus

    style Artifact opacity:1,stroke-width:3px
    style ScanRun opacity:1,stroke-width:3px
```

## Fields

- **`WatchedRoot.path` + `relative_path`**: the artifact's full location.
- **`id`**: not derived from the path, so it survives renames.
- **`hash`**: content fingerprint. `None` for files over the size limit.
- **`file_id`**: the OS's ID for the file, kept through renames, so a file renamed and edited keeps its `id`. `None` on drives without one.
- **`fingerprint`**: a simhash of the first 8 KB's lines. Similar files get similar fingerprints. `None` for binary files.
- **`size` + `modified_at`**: if both are unchanged, the file isn't hashed again.
- **`kind`**: what the file is (`ArtifactKind`).
  - **`script`**: code you run directly, e.g. `backup.py`, `deploy.sh`.
  - **`wrapper`**: a small script that runs another program, e.g. `run_backup.bat`.
  - **`source`**: code that's part of a bigger program, imported or compiled, e.g. `models.py`, `User.java`.
  - **`notebook`**: a Jupyter notebook, `.ipynb`. The AI only sees its code cells, so evidence lines count those.
  - **`binary`**: a compiled program, e.g. `.exe`, `.jar`.
  - **`config`**: settings files, e.g. `.yaml`, `.ini`, `package.json`.
  - **`data`**: input or output files, e.g. `.csv`, `.json`.
  - **`documentation`**: notes and READMEs, e.g. `README.md`.
  - **`unknown`**: anything Code Kamaji can't classify yet.
- **`language`**: for code, e.g. `Python`. `None` otherwise.
- **`confidence` + `reasons`**: how sure the rules are (0 to 1) and why, e.g. `extension .py`, `has a main entry point`.
- **`sensitive_reason`**: why the file may hold secrets, e.g. `secret file name`. `None` if it doesn't. Sensitive files are never copied to the library or sent to AI. Config files are sensitive by default. Code that only reads a secret, e.g. `request.form["password"]`, isn't.
- **`classifier_version`**: version of the rules that set `kind`. Better rules only redo older results.
- **`status`**: see [states](states.md).
- **`Artifact.error`**: the current problem reading the file, e.g. permission denied. `None` if there is none. Not a state.
- **`Explanation`**: keyed by `hash`, `model` and `prompt_version`, so an edit, a new model or new topics get a new one.
  - **`evidence`**: line numbers that back the answer. Each must be a line the model was shown.
  - **`error`**: why the answer failed the checks. `None` if it passed. A failed one is only retried with `POST /artifacts/{id}/explanation`.
- **`ScanRun.trigger`**: why a scan ran (`ScanTrigger`).
  - **`startup`**: every time Code Kamaji starts.
  - **`scheduled`**: every `full_scan_interval_days`.
  - **`manual`**: `POST /scans`.
  - **`config_changed`**: `POST /config/reload` added a watched folder (scans just that folder) or changed `ignore` or `deny_paths` (full scan).
  - **`folder_returned`**: a missing watched folder is back, e.g. a drive plugged in. Checked every minute, scans just that folder.

## Rules

- **Family**: found on request from the DB, never saved, so it can't go stale. Only active artifacts join.
  - **`duplicate`**: same `hash` as the mainline, whatever its name.
  - **`variant`**: same name and kind, `fingerprint` at most 10 bits apart, e.g. an edited copy.
  - **`mainline`**: the newest `modified_at`, likely the copy in use.
  - Members link through each other, e.g. a variant of a renamed copy joins too.
- **Unit**: built on request for a library plan, never saved.
  - **`project`**: the highest folder with a project file, e.g. `pyproject.toml`, `package.json`, a README or a license. Copied whole, layout kept, except sensitive files. The watched folder itself never counts.
  - **`files`**: a loose script, wrapper, notebook or source file, plus the loose files it runs, imports or reads, e.g. a `.csv`. A data file goes with the newest code that names it. Loose files no code names aren't in the plan.
- **PlannedFile**: one per unit member, in a plan kept in memory until the next `POST /library/plan`.
  - **`topic`**: the library folder. The most common topic in the AI's explanations, else the topic with the most hints in names and code, else `other`. `topic_source` says which. Topics are a fixed list, set by `topics` in the config.
  - **`target`**: `<topic>/<unit name>/<path in the unit>`, or `<topic>/<file name>` for a single file. Taken names get `-2`, `-3`. Once copied, a file keeps its place, even if its topic changes.
  - **`skip`**: sensitive, too big (over 10 MB for a data file), a copy of a project or file that is copied, an older version of a loose file, or a library copy you edited or deleted.

## Not in the model

- **Inbox items** (scan requests, event batches): short-lived, never saved.
- **Library runs**: read from the library's git log, not the DB. Undo is a `git revert`.
