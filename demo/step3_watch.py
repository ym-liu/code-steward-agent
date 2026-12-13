"""Step 3: Code Kamaji notices file changes by itself: `uv run python -m demo.step3_watch`."""

import httpx2

from demo.client import find_file, find_watched, get, pause, run, section, title, wait_until

NAME = "hello.py"
NEW_NAME = "hello_renamed.py"


def main(client: httpx2.Client) -> None:
    title("3. It notices changes by itself")
    watched = find_watched(client)
    file, renamed = watched / NAME, watched / NEW_NAME
    print(f"  Keep this folder and the server's terminal visible: {watched}")

    pause(f"CREATE {NAME}")
    file.write_text('print("hello")\n', encoding="utf-8")
    section(f"Created {NAME}")
    created = wait_until(lambda: find_file(client, NAME), "Code Kamaji to see it")
    print(f"  Found: {created['kind']}, {created['language']}, {created['size']} bytes, ID {created['id']}")

    pause("EDIT it")
    file.write_text('print("hello")\nprint("hello again")\n', encoding="utf-8")
    section(f"Edited {NAME}")
    path = f"/artifacts/{created['id']}"
    wait_until(lambda: get(client, path)["hash"] != created["hash"], "the new content")
    print(f"  Saved: {created['size']} -> {get(client, path)['size']} bytes")

    pause("RENAME it")
    file.replace(renamed)
    section(f"Renamed to {NEW_NAME}")
    moved = wait_until(lambda: find_file(client, NEW_NAME), "the rename")
    print(f"  Moved: {'same ID' if moved['id'] == created['id'] else 'new ID'}, {moved['id']}")

    pause("DELETE it")
    renamed.unlink()
    section(f"Deleted {NEW_NAME}")
    path = f"/artifacts/{moved['id']}"
    wait_until(lambda: get(client, path)["status"] != "active", "the delete")
    print(f"  Status: {get(client, path)['status']}")


if __name__ == "__main__":
    run(main)
