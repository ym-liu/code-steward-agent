"""Step 3: Code Kamaji notices file changes by itself, live. Watch the server terminal too."""

from pathlib import Path

from _client import find_file, get, pause, step, title, wait_until

title("3. It notices changes by itself")

watched = Path(get("/system/status")["file_watcher"]["watched"][0])
new_file = watched / "demo_notes.md"
renamed_file = watched / "demo_notes_renamed.md"
print(f"  watched folder: {watched}")
print("  (tip: open it in Explorer and keep the server terminal visible)")

pause("Press Enter to CREATE a file")
step(f"Created {new_file.name}")
new_file.write_text("# Demo notes\n\nWritten during the demo.\n", encoding="utf-8")
created = wait_until(lambda: find_file(new_file.name), "Code Kamaji to see the new file")
if created:
    print(f"  found it:  id {created['id']}, type {created['artifact_type']}")

pause("Press Enter to EDIT it")
step(f"Edited {new_file.name}")
new_file.write_text(new_file.read_text(encoding="utf-8") + "\nOne more line.\n", encoding="utf-8")
edited = wait_until(
    lambda: (f := find_file(new_file.name)) and f["hash"] != created["hash"] and f,
    "the new content to be saved",
)
if edited:
    print(f"  change: {edited['change_type']}, new hash {edited['hash'][:12]}...")

pause("Press Enter to RENAME it")
step(f"Renamed to {renamed_file.name}")
new_file.rename(renamed_file)
moved = wait_until(lambda: find_file(renamed_file.name), "the rename to be noticed")
if moved:
    same = "the same id" if moved["id"] == created["id"] else "a NEW id"
    print(f"  change: {moved['change_type']}, it kept {same} ({moved['id']})")

pause("Press Enter to DELETE it")
step(f"Deleted {renamed_file.name}")
renamed_file.unlink()
gone = wait_until(lambda: find_file(renamed_file.name) is None, "the file to disappear from the list")
if gone:
    print("  removed from Code Kamaji's list")
