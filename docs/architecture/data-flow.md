# Data flow

How files become saved artifacts, and which thread does each step.

```mermaid
flowchart TB
    subgraph watcherThread["Watcher thread"]
        direction LR
        osEvents["OS file events"] --> filter["Drop out-of-scope files<br/>see scope rules"]
    end

    subgraph apiThread["API thread (uvicorn)"]
        direction LR
        scanCommand["POST /scans"]
        lifecycle["POST /system/start<br/>POST /system/stop<br/>POST /config/reload"]
        reads["GET /artifacts<br/>GET /system/status"]
    end

    inbox[["<b>Inbox</b><br/>batches changed paths"]]

    subgraph loopThread["Service loop thread"]
        timer["Timer<br/>startup, then e.g. monthly"] --> walk
        take["Take request"] --> walk["Walk<br/>all folders, or batch paths"]
        walk --> check["Check each file<br/>stat, hash if changed"]
        check --> compare["Compare with DB<br/>new, modified, moved, deleted"]
        compare --> classify["Classify<br/>new, modified, older rules"]
        classify --> save["Save<br/>artifacts, scan run or batch log"]
    end

    db[("SQLite")]

    filter -- "changed paths" --> inbox
    scanCommand -- "scan request" --> inbox
    inbox --> take
    lifecycle -- "starts, stops, new settings" --> loopThread
    save --> db
    reads -. "read only" .-> db
```

## What starts a scan

- **Timer**: a full scan at startup, then every `full_scan_interval_days`, e.g. 30. Catches what the watcher missed.
- **First scan vs later**: same code. The first scan hashes every file, so it can take months. Later ones only hash files whose size or `modified_at` changed, but still walk everything: skipping the walk needs the OS change log, which needs admin.
- **Watcher**: changed paths go to the inbox. It hands them over as a batch at N paths, after a few quiet seconds, or after a max wait, whichever comes first (all set in `watcher_batch` in the config). When the OS drops events, the whole watched folder is batched. Folders in `poll_folders` (drives that send no events) are compared with their last look every `poll_seconds` instead. Over 10,000 waiting paths merge into their folders. A failed batch is retried with growing pauses.
- **One job at a time**: batches and requests wait while a full scan runs. A full scan that's due drops the waiting batch, since it starts after those changes.
- **API**: `POST /scans` puts a scan request in the inbox. `POST /events` (only with `allow_fake_events`) hands paths to the inbox as if the watcher saw them.
- **Missing folders**: tried again every minute. One that's back, e.g. a drive plugged in, is watched again and gets its own scan.
- **Config reload**: a new watched folder gets its own scan, since its existing files fire no events. New `ignore` or `deny_paths` rules get a full scan. A running scan the change affects is interrupted and redone.

## Steps

- **Scope rules**: `services/rules/scope.py` skips protected and ignored paths. Used by the watcher (passed in by `main.py`), the walk and the API.
- **Walk**: a full scan walks every watched folder. A batch only checks its own paths. A moved or deleted folder counts as every path under it. Skips symlinks.
- **Check each file**: hash only if size or `modified_at` changed.
- **Compare with DB**: sorts files into new, modified, moved and deleted. A batch only judges its own paths. A move is one path vanishing and another appearing with the same file ID (from the OS, kept through renames), or else the same hash. Artifacts deleted in the last 5 minutes count as vanished too, for renames split over two batches.
- **Classify**: new and modified files, plus files classified by older rules (`classifier_version`).
- **Save**: in chunks, so a long scan shows progress. Full and requested scans get a scan run. Watcher batches get a log line instead, e.g. paths checked, changes, duration.

## From artifacts to the library

```mermaid
flowchart LR
    db[("SQLite")] --> explain["Explain<br/>local AI, while idle"]
    explain -- "summary, topic" --> db
    db --> plan["Plan<br/>group, pick topics, skip copies"]
    plan --> review{{"You review"}}
    review --> run["Run<br/>copy, commit"]
    run --> library[("Library")]
    run -. "undo: git revert" .-> library
```

- **Explain** (optional): scripts, wrappers and notebooks, newest first. Secrets are hidden before the AI sees a file, and its answer is checked.
- **Plan**: `POST /library/plan`. Topics come from the AI's answers, else from keyword hints. See [domain](domain.md#rules).
- **Run**: `POST /library/runs`. Files that changed since the plan are skipped.

## Ownership

- **Service loop**: writes artifacts and scan runs, and is the only thing that scans. Runs at idle CPU and disk priority.
- **Explainer thread**: writes AI explanations, one file at a time, only while the computer is idle. Starts and stops with the loop.
- **Library writer thread**: copies a plan's files into the library and commits them, one run at a time. Writes only inside the library, never the DB.
- **Watcher thread**: drops ignored events and queues the rest. Never scans, never touches the DB.
- **API thread**: reads the DB through services, builds library plans, sends scan requests and new settings, starts and stops the loop.
