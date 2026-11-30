"""For rehearsing only: undo the last organize run, so step 6 can run again."""

import sys

from _client import get, post, title, wait_until

title("Reset: undo the last organize run")

last = get("/organization/execution/status").get("last_run")
if not last or last.get("state") != "complete":
    sys.exit("  nothing to undo")

run_id = last["run_id"]
post("/organization/undo", {"run_id": run_id})
done = wait_until(lambda: get(f"/organization/runs/{run_id}")["state"] == "undone", "the undo", timeout=180)
print("  undone: the library copies are removed" if done else "  check GET /organization/execution/status")
