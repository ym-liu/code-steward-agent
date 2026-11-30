"""Step 6: copy the files into the library as the plan says, and save a git commit. Originals stay untouched."""

import sys
from pathlib import Path

from _client import get, post, step, title, wait_until

title("6. Organize: copy the files into the library")

plan_id = get("/organization/status")["plan_id"]
if not plan_id:
    sys.exit("  no plan yet: build one first with POST /organization/plan")

step("Copying")
run_id = post("/organization/execute", {"plan_id": plan_id})["run_id"]
run = wait_until(lambda: (r := get(f"/organization/runs/{run_id}"))["state"] not in ("running",) and r,
                 "the copy to finish", timeout=180)
if run is None:
    sys.exit("  still running: check GET /organization/execution/status")

print(f"  state: {run['state']}")
for result, count in run["summary"].items():
    print(f"  {result:<14} {count}")

library = Path(run["library_path"])
step(f"Library folder: {library}")
for folder in sorted(p for p in library.iterdir() if p.is_dir() and p.name != ".git"):
    files = [p for p in folder.rglob("*") if p.is_file()]
    print(f"  {folder.name}/  ({len(files)} files)")

step("Git commit")
for commit in run.get("commits", []):
    if commit.get("subject"):
        writer = "the AI" if commit.get("subject_by") == "ai" else "the program (no AI answer)"
        print(f"  \"{commit['subject']}\"  - message written by {writer}")
    else:
        print(f"  {commit.get('message') or commit.get('error')}")
