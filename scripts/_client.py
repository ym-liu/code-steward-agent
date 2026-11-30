"""Small helpers shared by the demo scripts: talk to the API and print readable output."""

import json
import time
import urllib.parse
import urllib.request

BASE = "http://127.0.0.1:8000"


def get(path, **params):
    url = BASE + path + ("?" + urllib.parse.urlencode(params) if params else "")
    with urllib.request.urlopen(url, timeout=30) as response:
        return json.load(response)


def post(path, body=None):
    data = json.dumps(body or {}).encode()
    request = urllib.request.Request(BASE + path, data=data, method="POST", headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def find_file(name):
    """The saved artifact whose path contains name, or None."""
    items = get("/artifacts", path_contains=name, limit=5)["items"]
    return items[0] if items else None


def wait_until(check, what, timeout=60):
    """Call check() every second until it returns something truthy, printing dots meanwhile."""
    print(f"  waiting for {what}", end="", flush=True)
    start = time.time()
    while time.time() - start < timeout:
        result = check()
        if result:
            print(f" ({time.time() - start:.0f} s)")
            return result
        print(".", end="", flush=True)
        time.sleep(1)
    print(" timed out")
    return None


def title(text):
    print()
    print("=" * 60)
    print(f"  {text}")
    print("=" * 60)


def step(text):
    print()
    print(f">> {text}")


def pause(text="Press Enter to continue..."):
    input(f"\n   [{text}]")
