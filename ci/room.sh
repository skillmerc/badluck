#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# Is there room for a virtax on the disk of this machine? It keeps 20 GiB free, or 2 percent if that is more, and under
# that its machines stand still and say nothing. An hour of hunting in the README's shop took 2 GiB on top.
# With MAKE_ROOM=true it makes room first if there is too little, but only on a machine of GitHub's own, which lives for
# one job. Anywhere else these directories would be gone for good.
set -euo pipefail
large=(/usr/local/lib/android /usr/share/dotnet /usr/local/.ghcup /opt/hostedtoolcache/CodeQL)

disk=/var/lib/virtax/storage
until [ -e "$disk" ]; do disk=$(dirname "$disk"); done
look() { read -r free all < <(df -BM --output=avail,size "$disk" | tail -n 1 | tr -d M); }
github() { [ "${RUNNER_ENVIRONMENT:-}" = github-hosted ]; }
gb() { echo "$(($1 / 1024)).$(($1 % 1024 * 10 / 1024)) GB"; }

look
kept=$((all / 50 > 20480 ? all / 50 : 20480))
needed=$((kept + 3072))
if [ "$free" -lt "$needed" ] && [ "${MAKE_ROOM:-}" = true ] && github; then
  echo "Only $(gb "$free") of the disk are free. Deleting the tools for Android, .NET, Haskell and CodeQL. That takes a minute or two ..."
  sudo rm -rf "${large[@]}" || true  # what counts is how much is free now
  look
  echo "Now $(gb "$free") are free."
fi
[ "$free" -lt "$needed" ] || exit 0

if github && [ "${MAKE_ROOM:-}" != true ]; then
  advice="Write make-room: true under 'with:' in this step. That deletes the tools for Android, .NET, Haskell and CodeQL from GitHub's machine, for this job only."
else
  advice="Make room on $disk."
fi
said="badluck needs $((needed / 1024)) GB of free disk, and this machine has $(gb "$free"). virtax keeps $((kept / 1024)) GB free and does not start with less. $advice"
echo "${GITHUB_ACTIONS:+::error title=Too little room on the disk::}$said" >&2
exit 1
