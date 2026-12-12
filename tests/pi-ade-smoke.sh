#!/usr/bin/env bash
# Run the unmodified development extension in an isolated local VS Code window.
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
export PI_ADE_SMOKE_RESULT="$work/result"
"${VSCODE_EXECUTABLE:-code}" --wait --user-data-dir="$work/data" --extensions-dir="$work/extensions" \
  --disable-extensions --skip-welcome --skip-release-notes \
  --extensionDevelopmentPath="$PWD/vscode/pi-ade" --extensionTestsPath="$PWD/tests/pi-ade-smoke.js"
# Some CLI launchers return success even if the extension host test failed.
if [[ ! -f "$PI_ADE_SMOKE_RESULT" ]]; then
  echo 'Pi ADE smoke did not finish; set VSCODE_EXECUTABLE to the VS Code desktop binary.' >&2
  exit 1
fi
echo 'Pi ADE: extension activated, view focused, terminal registered and removed'
