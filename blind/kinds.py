# SPDX-License-Identifier: AGPL-3.0-only
"""Sort what a hunt found by its message.

Usage: kinds.py <what the hunt printed> <file with the message of the issue> <folder>
Writes into the folder: `read`, the line of one future of each kind, and `again`, up to three with the message of the
issue."""

import re
import sys
from collections import defaultdict
from pathlib import Path

found, message, folder = Path(sys.argv[1]).read_text(), Path(sys.argv[2]).read_text().strip(), Path(sys.argv[3])
told = re.search(r"^\d+ futures in \d+ s, \d+ failed\.", found, re.MULTILINE)
print(told[0] if told else "The hunt did not come to its end.")
finds = re.findall(r"^After (\d+) s future (\d+) fails, (.*)\n  (.*)$", found, re.MULTILINE)
right = [find for find in finds if re.search(message, find[2])]
print(f"With the message of the issue: {len(right)}")
if right:
    print(f"The first of these: future {right[0][1]}, after {right[0][0]} s")
kinds = defaultdict(list)
for find in finds:
    kinds[find in right, re.sub(r"\d+", "N", find[2])[:200]].append(find)
for (issue, kind), these in sorted(kinds.items(), key=lambda item: -len(item[1])):
    print(f"- {len(these)} times{', the issue' if issue else ''}: `{kind}`")
(folder / "read").write_text("".join(f"{these[0][3]}\n" for these in list(kinds.values())[:6]))
(folder / "again").write_text("".join(f"{find[3]}\n" for find in right[:3]))
