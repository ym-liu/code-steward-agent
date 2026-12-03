# TODO

Small things to come back to later.

## Scanning

- **Renames split across batches**: a rename shows up as "file deleted" + "file created". If they land in different batches, it looks like a new file. Fix: wait a bit before marking a file deleted.
- **Watcher during a long full scan**: batches wait until the full scan ends, so during a months-long first scan, changes to files it already passed show up late. Fix: resumable full scans, or running batches between files.
- **Folder back after unplugging**: a watched folder that comes back is only watched again after the next full scan. Fix: retry missing folders on a timer.
- **Network and USB drives**: they often don't report changes. Fix: scan those folders on a timer instead.
- **Back off while the user is busy**: pause heavy work while the computer is in use, like Windows Search does.
- **OS change log**: Windows (USN journal) and macOS (FSEvents) keep a log of file changes. Reading it would skip the full scan at startup. Windows needs admin, Linux has none.

## Identity and classifying

- **File ID**: the OS gives every file an ID (inode on Linux/macOS) that survives renames. Store it to detect renames without reading the file.
- **Variants of tiny files**: any edit to a 1 or 2 line file changes most of its fingerprint, so its variants aren't found. Fix: compare short files line by line.
- **Variants past 8 KB**: fingerprints only see the first 8 KB, so files that differ later look like close variants.
- **Plugins per file type**: one small extractor per file type, so supporting a new type doesn't change the core.

## Decisions to keep

- **AI**: ask the prof how much AI is expected, e.g. writing each script's purpose and usage.
- **`/logs`**: flag it in the status when the log file can't be written.

## Tooling

- **Protect `main`**: in the GitHub repo settings, require CI to pass before a PR can merge.
- **`.gitignore`**: add `*.log` and `.env` as soon as those files exist.
