# SPDX-License-Identifier: AGPL-3.0-only
"""Run the README's commands, word for word, and see that they say what the README says they do.

Every block of commands that is followed by a block of text is given to one and the same shell, which starts in an empty
directory. Each line of the text has to come out, except for lines that have "..." in them."""

import re
import subprocess
import sys
import tempfile
from pathlib import Path

BLOCKS = re.compile(r"^```sh\n(.*?)^```\n+^```text\n(.*?)^```$", re.MULTILINE | re.DOTALL)
OVER = "@@ over"


def say(shell: "subprocess.Popen[str]", commands: str) -> set[str]:
    """Give commands to the shell, show what comes out, and return its lines."""
    assert shell.stdin
    assert shell.stdout
    shell.stdin.write(f"{commands}echo '{OVER}'\n")
    shell.stdin.flush()
    lines = set()
    for line in shell.stdout:
        if line.strip() == OVER:
            break
        print(line, end="", flush=True)
        lines.add(line.strip())
    return lines


def main(readme: Path) -> int:
    blocks = BLOCKS.findall(readme.read_text())
    missing = []
    with (
        tempfile.TemporaryDirectory() as empty,
        subprocess.Popen(["bash"], cwd=empty, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as shell,
    ):
        for commands, expected in blocks:
            print(f"\n{commands}", flush=True)
            lines = say(shell, commands)
            missing += [line for line in expected.splitlines() if "..." not in line and line.strip() not in lines]
    for line in missing:
        print(f"The README also has: {line}")
    print(f"\n{len(blocks)} blocks of the README, {len(missing)} lines did not come out.")
    return 1 if missing or not blocks else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
