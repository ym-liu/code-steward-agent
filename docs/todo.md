# TODO

Small things to come back to later.

## Scanning

- **Watcher during a long full scan**: batches wait until the full scan ends, so during a months-long first scan, changes to files it already passed show up late. Fix: resumable full scans, or running batches between files.
- **Back off while the user is busy**: pause scans while the computer is in use, like Windows Search does. The AI already does.
- **OS change log**: Windows (USN journal) and macOS (FSEvents) keep a log of file changes. Reading it would skip the full scan at startup. Windows needs admin, Linux has none.

## Identity and classifying

- **Variants of tiny files**: any edit to a 1 or 2 line file changes most of its fingerprint, so its variants aren't found. Fix: compare short files line by line.
- **Variants past 8 KB**: fingerprints only see the first 8 KB, so files that differ later look like close variants.
- **Inside archives**: `.zip` and `.tar` files are `data`. Backups of code often hide in them. Listing their files (never extracting) would find it.
- **Plugins per file type**: one small extractor per file type, so supporting a new type doesn't change the core.

## Library

- **Config files**: sensitive by default, so a project is copied without its `pyproject.toml`, and may not run.
- **Unsure topics**: one matching hint is enough to pick a topic. Weak picks could be marked for review.

## Decisions to keep

- **AI**: ask the prof how much AI is expected, e.g. writing each script's purpose and usage.
- **`/logs`**: flag it in the status when the log file can't be written.

## Tooling

- **Protect `main`**: in the GitHub repo settings, require CI to pass before a PR can merge.
- **`.gitignore`**: add `*.log` and `.env` as soon as those files exist.
