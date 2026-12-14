#!/bin/sh
# Rebuilds StarPilot's mapd shadow (openpilot/starpilot/maps/provider/mapd and manifest.json) with Tandem's
# clock_retry.patch, using StarPilot's own packager (starpilot/maps/package_shadow.py) in a Linux ARM64 container
# (Ubuntu 24.04 and Go 1.25.1, as mapd_repo/Dockerfile builds). Run it after an upstream merge changes mapd_repo or
# the provider: it applies the patch when it isn't there, then rebuilds. Needs podman (or CONTAINER_ENGINE=docker)
# that can run arm64 images; Go modules are downloaded once into MAPD_BUILD_CACHE.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../../../.." && pwd)
GIT_DIR=$(cd "$ROOT" && cd "$(git rev-parse --git-common-dir)" && pwd)
CACHE=${MAPD_BUILD_CACHE:-$HOME/.cache/tandem-tools/mapd-build}
ENGINE=${CONTAINER_ENGINE:-podman}

cd "$ROOT"
if ! git apply --reverse --check --directory=mapd_repo "$HERE/clock_retry.patch" 2>/dev/null; then
  git apply --directory=mapd_repo "$HERE/clock_retry.patch"
  echo "applied clock_retry.patch to mapd_repo"
fi

mkdir -p "$CACHE/gomod"
"$ENGINE" build -q --arch arm64 -t tandem-mapd-build -f "$HERE/Containerfile" "$HERE" >/dev/null
"$ENGINE" run --rm --arch arm64 -e GOMODCACHE=/gomod -v "$CACHE/gomod:/gomod" -v "$ROOT:$ROOT" -v "$GIT_DIR:$GIT_DIR" \
  -w "$ROOT" tandem-mapd-build sh -c "git config --global --add safe.directory '*' &&
    (cd mapd_repo && go mod download) &&
    PYTHONPATH='$ROOT' python3 -m openpilot.starpilot.maps.package_shadow --go /usr/local/go/bin/go"
