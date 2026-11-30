"""Step 4: the local AI's explanation of one file (written beforehand, this only reads it).

Usage: python 4_explain.py [part of a file path]   (default: lab_project/train.py)
"""

import sys

from _client import find_file, get, step, title

name = sys.argv[1] if len(sys.argv) > 1 else "lab_project\\train.py"

title(f"4. What does {name} do? (local AI)")

progress = get("/analysis/status")
print(f"  model: {progress['model']}, files explained: {progress['explained_contents']}, "
      f"waiting: {progress['waiting_files']}")

found = find_file(name)
if found is None:
    sys.exit(f"  no file matching {name!r}")
explanation = get(f"/analysis/{found['id']}")
answer = explanation.get("analysis")
if not answer:
    sys.exit(f"  not explained yet ({explanation.get('status')})")

step("Purpose")
print(f"  {answer['purpose']}")
for label, key in [("Inputs", "inputs"), ("Outputs", "outputs"), ("How to use it", "usage"),
                   ("Depends on", "dependencies")]:
    step(label)
    for item in answer.get(key) or ["-"]:
        print(f"  - {item}")
