"""Run the README's commands, word for word, and see that they say what the README says they do.

A block of commands that is followed by a block of text is run in an empty directory. Each line of the text has to come
out, except for lines that say "..."."""

import re
import subprocess
import sys
import tempfile
from pathlib import Path

BLOCKS = re.compile(r"^```sh\n(.*?)^```\n+^```text\n(.*?)^```$", re.MULTILINE | re.DOTALL)


def main(readme: Path) -> int:
    blocks = BLOCKS.findall(readme.read_text())
    missing = 0 if blocks else 1
    with tempfile.TemporaryDirectory() as empty:
        for commands, expected in blocks:
            print(commands, flush=True)
            said = subprocess.run(["bash", "-c", commands], cwd=empty, stdout=subprocess.PIPE, text=True, check=False)
            print(said.stdout, flush=True)
            lines = {line.strip() for line in said.stdout.splitlines()}
            for line in expected.splitlines():
                if line.strip() not in lines and "..." not in line:
                    print(f"The README also has: {line}")
                    missing += 1
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
