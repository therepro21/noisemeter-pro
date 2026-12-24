#!/usr/bin/env bash
set -euo pipefail
exec 9>/run/lock/noisemeter-update.lock
flock -n 9 || exit 0
rm -f /var/lib/noisemeter/update.request
STATUS=/run/noisemeter-update-status.json
WORK_DIR=$(mktemp -d /tmp/noisemeter-update.XXXXXX)
finish() {
  result=$?
  if (( result != 0 )); then
    echo '{"state":"failed"}' > "$STATUS"
  fi
  rm -rf -- "$WORK_DIR"
}
trap finish EXIT
echo '{"state":"running"}' > "$STATUS"
TAG=$(python3 - <<'PY'
import json, pathlib, re, urllib.request
with urllib.request.urlopen("https://api.github.com/repos/therepro21/noisemeter-pro/releases/latest", timeout=15) as response:
    tag = json.load(response)["tag_name"]
if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag):
    raise SystemExit("Invalid release")
installed = pathlib.Path("/opt/noisemeter-pro/VERSION").read_text().strip()
if tuple(map(int, tag[1:].split("."))) > tuple(map(int, installed.split("."))):
    print(tag)
PY
)
if [[ -n "$TAG" ]]; then
  git clone --depth 1 --no-checkout --branch "$TAG" https://github.com/therepro21/noisemeter-pro.git "$WORK_DIR/repository"
  git -C "$WORK_DIR/repository" checkout --detach "refs/tags/$TAG"
  [[ "v$(<"$WORK_DIR/repository/VERSION")" == "$TAG" ]]
  bash "$WORK_DIR/repository/installer/install.sh"
fi
echo '{"state":"complete"}' > "$STATUS"
