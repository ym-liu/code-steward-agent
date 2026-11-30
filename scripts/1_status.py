"""Step 1: Code Kamaji is running and has found the files in the watched folder."""

from collections import Counter

from _client import get, step, title

title("1. Is it running, and what did it find?")

status = get("/system/status")
step("Service")
print(f"  state:     {status['state']}")
print(f"  watching:  {', '.join(status['file_watcher']['watched'])}")

files = get("/artifacts", limit=1000)["items"]
step("Files found")
print(f"  {len(files)} files, last checked {get('/scan/status')['last_scan_at'][:19].replace('T', ' ')} UTC")
step("Files by type")
for kind, count in Counter(f["artifact_type"] for f in files).most_common():
    print(f"  {kind:<24} {count}")

step("Files by language")
for language, count in Counter(f["language"] or "-" for f in files).most_common():
    print(f"  {language:<24} {count}")
