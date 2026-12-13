"""Step 6: everything Code Kamaji did is in its log: `uv run python -m demo.step6_logs`."""

from datetime import datetime

import httpx2

from demo.client import get, run, section, title


def main(client: httpx2.Client) -> None:
    title("6. What did it do?")
    section("The last 20 log entries, oldest first")
    for entry in reversed(get(client, "/logs", limit=20)["items"]):
        time = datetime.fromisoformat(entry["time"]).astimezone()
        print(f"  {time:%H:%M:%S} {entry['level']:<7} {entry['message']}")


if __name__ == "__main__":
    run(main)
