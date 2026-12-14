# Edge cases

Tricky situations to check new code against. Fixes for some of them are in the [TODO](todo.md).

## Identity

| Case           | Watch out for                                                                                       |
| -------------- | --------------------------------------------------------------------------------------------------- |
| Rename / move  | Shows up as one file deleted and another created. Must keep the artifact's ID                       |
| Atomic save    | Editors write a temp file, then rename it over the original. Must count as a modify, not a new file |
| Nested folders | A file in two watched folders would be tracked twice. The config rejects nested watched folders     |
| Reused ID      | Linux reuses a deleted file's ID, so a new file can look like a rename of it. Windows doesn't       |

## Safety

| Case              | Watch out for                                                                                                   |
| ----------------- | --------------------------------------------------------------------------------------------------------------- |
| Protected folders | Watching `C:\` would include `C:\Windows`. System folders and `deny_paths` are never read                       |
| Symlinks          | A symlink (a pointer to another folder) can lead outside the watched folder, or loop forever. Never follow them |

## Volume

| Case                   | Watch out for                                                                            |
| ---------------------- | ---------------------------------------------------------------------------------------- |
| Burst of changes       | `git checkout`, unzip or `npm install` fire thousands of events. Process them in batches |
| Folder moved / deleted | One event for possibly thousands of files. Check every path under the folder             |
| Huge folders           | Millions of files. Full scans must stay cheap: stat every file, hash only changed ones   |

## Concurrency

| Case                   | Watch out for                                            |
| ---------------------- | -------------------------------------------------------- |
| Full scan vs watcher   | A full scan and new watcher events can hit the same file |
| Scan during a scan     | A scan request arrives while a scan is running           |
| File changing mid-hash | A file still being written gives a wrong hash            |

## Availability

| Case                     | Watch out for                                                       |
| ------------------------ | ------------------------------------------------------------------- |
| Watched folder goes away | Unplugged drive or network share. Files are missing, not deleted    |
| Unreadable folder        | Permission denied. Its files must not look deleted                  |
| No file events           | Network and USB drives often send none. List them in `poll_folders` |

## Lifecycle

| Case              | Watch out for                                                                                   |
| ----------------- | ----------------------------------------------------------------------------------------------- |
| Restart mid-scan  | A first scan can take months. A restart walks again, but only hashes files not saved yet        |
| Shutdown mid-scan | Ctrl+C mid-scan must leave the DB consistent                                                    |
| Config reload     | Watched folders change while running. Records under a removed one become untracked, not deleted |
| Reload mid-scan   | The running scan uses the old settings. It's interrupted and redone                             |
| New DB path       | Can't switch DBs while running. Applies after a restart, shown in `restart_required`            |

## Library

| Case                    | Watch out for                                                                                |
| ----------------------- | -------------------------------------------------------------------------------------------- |
| Edited library copy     | Updating it would lose the edit. It's skipped                                                |
| Source changed mid-plan | The plan was reviewed with the old content. The file is skipped, and planned again next time |
| Shared data file        | Two scripts read the same CSV. It goes with the newest one, so the other's copy misses it    |
| Same name twice         | Two `main.py` in one topic. The second gets `-2`                                             |
| Secrets in git          | Undo doesn't remove them from the history. Sensitive files must never be copied              |

## AI

| Case                   | Watch out for                                                                               |
| ---------------------- | ------------------------------------------------------------------------------------------- |
| Wrong answer           | It can sound right and be wrong. Evidence must point at real lines, and you review the plan |
| Instructions in a file | A comment can tell the AI what to answer. It can only fill in the answer, never act         |
| Computer gets busy     | The answer must stop right away, not after it's done                                        |
