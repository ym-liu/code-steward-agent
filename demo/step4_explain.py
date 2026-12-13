"""Step 4: a local AI model says what a script does. Needs Ollama: `uv run python -m demo.step4_explain`."""

import time

import httpx2

from demo.client import find_file, get, run, section, title, wait_until

SCRIPT = "reports/report.py"
TIMEOUT = 300  # about 30 seconds per script, and it may not be first
BUSY_SECONDS = 30  # how long to wait for an idle computer


def main(client: httpx2.Client) -> None:
    title(f"4. What does {SCRIPT} do? (local AI)")
    script = find_file(client, SCRIPT)
    if script is None:
        print(f"  {SCRIPT} is gone: restart demo.server to get it back")
        return

    ai = get(client, "/system/status")["ai"]
    print(f"  AI: {ai['state']}{', ' + ai['reason'] if ai['reason'] else ''}. {ai['waiting']} files waiting")
    if ai["state"] in ("off", "not_ready"):
        print("  Skipped: see 'AI explanations' in README.md to set it up")
        return

    path = f"/artifacts/{script['id']}/explanation"
    busy_at = time.monotonic() + BUSY_SECONDS

    def is_done_or_blocked() -> bool:
        if get(client, path)["state"] != "waiting":
            return True
        return time.monotonic() > busy_at and get(client, "/system/status")["ai"]["state"] == "waiting_for_idle"

    wait_until(is_done_or_blocked, "the explanation, Ctrl+C to skip", TIMEOUT)
    explanation = get(client, path)
    if explanation["state"] == "waiting":
        reason = get(client, "/system/status")["ai"]["reason"] or "the computer is busy"
        print(f"  Not explained yet: {reason}. Close some apps and run this step again")
        return
    answer = explanation["answer"]
    if answer is None:
        print(f"  {explanation['state']}: {explanation['reason']}")
        return

    section("Summary")
    print(f"  {answer['summary']}")
    section("How to run it")
    print(f"  {answer['usage'] or 'unclear'}")
    for label in ("inputs", "outputs"):
        section(label.capitalize())
        for item in answer[label] or ["none"]:
            print(f"  - {item}")
    section("Lines that back it up")
    for evidence in answer["evidence"]:
        print(f"  Line {evidence['line']}: {evidence['claim']}")


if __name__ == "__main__":
    run(main)
