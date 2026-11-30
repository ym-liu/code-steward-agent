"""Step 5: the saved organization plan: which files go into which topic folder. Nothing is copied yet."""

import sys
import webbrowser

from _client import BASE, get, step, title

title("5. Where should each file go? (the plan)")

status = get("/organization/status")
if not status["plan_id"]:
    sys.exit("  no plan yet: build one first with POST /organization/plan")

summary = status["summary"]
print(f"  built:        {status['last_plan_at']}")
print(f"  topics from:  {status['topics_from']}")
print(f"  {summary['files']} files -> {summary['groups']} groups -> {summary['folders']} folders")

plan = get("/organization/plan")
folders = sorted(u["folder"] for u in plan["units"] if u.get("folder"))
current_topic = None
for folder in folders:
    topic, name = folder.split("/", 1)
    if topic != current_topic:
        step(f"{topic}/")
        current_topic = topic
    print(f"  {name}/")

print(f"\n  opening the readable plan page: {BASE}/organization/plan/page")
webbrowser.open(f"{BASE}/organization/plan/page")
