#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# A case as an image for Docker, called falsim-<case>. It is made as in blind/alone.sh, where each test of the blind
# test passed without badluck: `point` does nothing in it. Usage: image.sh <built case>
set -euo pipefail
case=$(realpath "$1")
image=$(sed -n 's/^image = "\(.*\)"$/\1/p' "$case/badluck.toml" 2> /dev/null || true)
[ -n "$image" ] || image=$(sed -n 's/^DEFAULT_IMAGE = "\(.*\)"$/\1/p' "$(dirname "$0")/../badluck/case.py")
docker build -q -t "falsim-$(basename "$case")" -f - "$case" <<END
FROM $image
USER 0
ENV HOME=/root
COPY . /case
RUN mkdir -p /usr/local/bin && echo '#!/bin/sh' > /usr/local/bin/point && chmod +x /usr/local/bin/point
WORKDIR /case
END
