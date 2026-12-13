"""Step 1: Code Kamaji is running and found the files: `uv run python -m demo.step1_scan`."""

from collections import Counter

import httpx2

from demo.client import get, run, section, title, wait_until


def main(client: httpx2.Client) -> None:
    title("1. Is it running, and what did it find?")
    wait_until(lambda: get(client, "/system/status")["last_scan"], "the startup scan")
    status = get(client, "/system/status")

    section("Agent")
    print(f"  State:    {status['state']}")
    print(f"  Watching: {', '.join(status['watched_folders'])}")
    print(f"  Memory:   {status['resources']['memory_mb']:.0f} MB")

    section("Startup scan")
    print(f"  {status['last_scan']['created']} new files, {status['last_scan']['skipped']} skipped")

    artifacts = get(client, "/artifacts")["items"]
    section("Files by kind")
    for kind, count in Counter(artifact["kind"] for artifact in artifacts).most_common():
        print(f"  {kind:<16} {count}")


if __name__ == "__main__":
    run(main)
