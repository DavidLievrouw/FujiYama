#!/usr/bin/env bash
set -uo pipefail

VERSION="${1:-0.1.0}"

read -rsp "GHCR token: " GHCR_TOKEN; echo
printf '%s' "$GHCR_TOKEN" | docker login ghcr.io -u DavidLievrouw --password-stdin || exit 1
unset GHCR_TOKEN

rc=0
for i in web cms matomo; do
  docker pull "ghcr.io/davidlievrouw/fuji-yama-$i:$VERSION" || { echo "FAILED: $i" >&2; rc=1; }
done

docker logout ghcr.io
exit $rc
