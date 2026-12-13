"""Step 2: kinds, sensitive files and copies, found by rules without AI: `uv run python -m demo.step2_files`."""

import httpx2

from demo.client import find_file, find_watched, get, pause, relative, run, section, title


def main(client: httpx2.Client) -> None:
    title("2. What are these files?")
    watched = find_watched(client)

    section("Every file gets a kind, from its name and first bytes")
    for artifact in get(client, "/artifacts")["items"]:
        name, language = relative(artifact["path"], watched), artifact["language"] or ""
        print(f"  {name:<26} {artifact['kind']:<14} {language:<8} {artifact['reasons'][-1]}")

    pause("see the SENSITIVE files")
    section("Never copied to the library or sent to AI")
    for artifact in get(client, "/artifacts", sensitive=True)["items"]:
        print(f"  {relative(artifact['path'], watched):<26} {artifact['sensitive_reason']}")

    pause("see the COPIES of reports/report.py")
    section("Copies and edited copies form a family")
    report = find_file(client, "reports/report.py")
    if report is None:
        print("  reports/report.py is gone: restart demo.server to get it back")
        return
    for member in get(client, f"/artifacts/{report['id']}")["family"]:
        print(f"  {relative(member['path'], watched):<26} {member['relation']}")


if __name__ == "__main__":
    run(main)
