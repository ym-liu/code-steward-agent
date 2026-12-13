# State machines

What changes state, and when.

| Machine  | Tracks                   | How many                       | Saved           |
| -------- | ------------------------ | ------------------------------ | --------------- |
| Service  | Is the agent on?         | One                            | No, memory only |
| Artifact | What happened to a file? | One per file                   | Yes             |
| Scan     | How did a scan end?      | One per full or requested scan | Yes             |
| AI       | What is the AI doing?    | One                            | No, memory only |

## Service

```mermaid
stateDiagram-v2
    [*] --> Stopped
    Stopped --> Running: start
    Running --> Stopping: stop
    Stopping --> Stopped: current step finished
```

| State    | Watches files               | Scans                      | Accepted commands |
| -------- | --------------------------- | -------------------------- | ----------------- |
| Stopped  | No                          | No                         | start             |
| Running  | Yes                         | Yes                        | stop, scan        |
| Stopping | Until the current step ends | Finishing the current step | none              |

- **Stopping**: `start` is rejected until the current step finishes, so two loops never run at once.
- **Ctrl+C**: the FastAPI shutdown handler calls `stop()` and waits.
- **Errors**: if a step fails, e.g. DB locked, the loop retries later with growing pauses instead of stopping.
- **Crash**: the process just ends. State is in memory, so nothing to clean up.
- **While stopped**: changes aren't seen. The startup scan catches up.

## Artifact

```mermaid
stateDiagram-v2
    [*] --> Active: discovered
    Active --> Active: modified, moved
    Active --> Missing: watched folder unavailable
    Missing --> Active: folder back, file found
    Missing --> Deleted: folder back, file gone
    Active --> Deleted: file deleted
    Active --> Untracked: ignored by config
    Untracked --> Active: included again, file found
    Untracked --> Deleted: file gone
```

| State     | Meaning                                          |
| --------- | ------------------------------------------------ |
| Active    | Tracked and up to date                           |
| Missing   | Watched folder unavailable, e.g. unplugged drive |
| Untracked | Still exists, but ignored by config              |
| Deleted   | Gone from disk                                   |

- **Records**: never removed. An artifact keeps its ID through every state.
- **History**: the DB keeps the identity, the library's git repo keeps copies of the content.

## Scan

```mermaid
stateDiagram-v2
    [*] --> Running: scan starts
    Running --> Completed: finished
    Running --> Failed: unrecoverable error
    Running --> Interrupted: stopped or crashed mid-scan
    Completed --> [*]
    Failed --> [*]
    Interrupted --> [*]
```

| State       | Meaning                                               | Needs attention |
| ----------- | ----------------------------------------------------- | --------------- |
| Running     | In progress                                           | No              |
| Completed   | Finished. Unreadable files are skipped and counted    | No              |
| Failed      | Hit an error it can't work around, e.g. DB unwritable | Yes             |
| Interrupted | Stopped from outside: stop, Ctrl+C, crash             | No              |

- **Full and requested scans only**: watcher batches get a log line instead, to keep thousands of rows out of the DB.
- **Created**: when the scan starts. Requested scans wait in the inbox until then.
- **Failed**: set by the scan when it catches the error.
- **Interrupted**: set on stop, or on the next startup for runs a crash left marked Running.

## AI

Shown as `ai` in `GET /system/status`, with a `reason` when it waits.

```mermaid
stateDiagram-v2
    [*] --> WaitingForIdle: file to explain
    WaitingForIdle --> Explaining: computer idle
    Explaining --> WaitingForIdle: next file, or computer busy
    Explaining --> Done: nothing left
    Done --> WaitingForIdle: new or edited file
```

| State            | Meaning                                         |
| ---------------- | ----------------------------------------------- |
| Waiting for idle | CPU busy, on battery, or not enough free memory |
| Explaining       | Working on one file                             |
| Done             | Nothing to explain                              |
| Not ready        | Ollama isn't running, or the model isn't pulled |
| Off              | `ai.enabled` is false                           |
| Stopped          | The agent is stopped                            |

- **Computer busy mid-answer**: the answer is dropped and the file waits again.
- **Done, not ready**: looks again every minute.
