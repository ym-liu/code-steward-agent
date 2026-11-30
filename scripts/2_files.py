"""Step 2: what kind of file each one is, found by rules at scan time (no AI)."""

from pathlib import Path

from _client import find_file, get, step, title

title("2. What kind of files are these? (rules, no AI)")

watched = Path(get("/system/status")["file_watcher"]["watched"][0])

step("Launchers: scripts that only start other programs")
for f in get("/artifacts", artifact_type="wrapper")["items"]:
    print(f"  {f['name']}")

step("Compiled programs")
for f in get("/artifacts", artifact_type="binary")["items"]:
    print(f"  {f['name']}")

step("Sensitive files: never copied into git")
for f in get("/artifacts", sensitive="true")["items"]:
    print(f"  {f['name']:<14} {f['sensitive_reason']}")

step("Exact duplicates: same content, different place")
for name in ["lab_project/backup/train.py", "process_logs (copy).py"]:
    found = find_file(name.replace("/", "\\"))
    if found:
        same = [str(Path(p).relative_to(watched)) for p in get(f"/artifacts/{found['id']}")["same_content_as"]]
        print(f"  {str(Path(found['path']).relative_to(watched)):<44} same as: {', '.join(same) or '-'}")
