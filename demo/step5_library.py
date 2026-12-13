"""Step 5: plans the library, copies files into it, updates and undoes: `uv run python -m demo.step5_library`."""

from pathlib import Path

import httpx2

from demo.client import find_file, find_watched, get, pause, post, relative, run, section, title, wait_until

EDITED = "reports/helpers.py"
PICKED_BY = {"ai": "AI", "hints": "keywords", "nothing": "no match"}


def main(client: httpx2.Client) -> None:
    title("5. A library of your code, sorted by topic")
    watched = find_watched(client)
    print(f"  Keep this folder visible: {get(client, '/config')['config']['library_path']}")

    pause("PLAN it. Nothing is copied yet")
    plan_id = _plan(client, watched)

    pause("COPY the files")
    _copy(client, plan_id)

    helpers = find_file(client, EDITED)
    if helpers is None:
        print(f"  {EDITED} is gone: restart demo.server to get it back")
        return
    pause(f"EDIT {EDITED} and plan again")
    with (watched / EDITED).open("a", encoding="utf-8") as file:
        file.write('\n\ndef shout(text):\n    return text.upper() + "!"\n')
    path = f"/artifacts/{helpers['id']}"
    wait_until(lambda: get(client, path)["hash"] != helpers["hash"], "Code Kamaji to see the edit")
    plan_id = _plan(client, watched)

    pause("UPDATE the library copy")
    _copy(client, plan_id)

    pause("UNDO the update")
    last_run = get(client, "/library/runs")["items"][0]
    undo = post(client, f"/library/runs/{last_run['commit']}/undo")
    section("Undone")
    print(f"  {undo['commit'][:7]} puts the old copy back. Your own {EDITED} keeps its edit")


def _plan(client: httpx2.Client, watched: Path) -> str:
    plan_id = post(client, "/library/plan")["id"]
    section("Plan: the file, what picked its topic, where it goes")
    for file in get(client, "/library/plan")["items"]:
        where = file["target"] or file["reason"].replace(str(watched), "").replace("\\", "/")
        picked_by = PICKED_BY.get(file["topic_source"], "")
        print(f"  {file['action']:<7} {relative(file['source'], watched):<26} {picked_by:<9} {where}")
    return plan_id


def _copy(client: httpx2.Client, plan_id: str) -> None:
    post(client, "/library/runs", {"plan_id": plan_id})
    section("Copying")
    wait_until(lambda: get(client, "/library/runs")["status"]["state"] != "copying", "the copies")
    runs = get(client, "/library/runs")
    if runs["status"]["reason"]:
        print(f"  {runs['status']['reason']}")
    for past_run in runs["items"]:
        print(f"  {past_run['commit'][:7]} {past_run['message']}{' (undone)' if past_run['undone'] else ''}")


if __name__ == "__main__":
    run(main)
