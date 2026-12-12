#!/usr/bin/env bash
# Check both standalone extensions without installing anything into the checkout.
set -euo pipefail
cd "$(dirname "$0")/.."
pi_root=${PI_PACKAGE_ROOT:-"$(npm root -g)/@earendil-works/pi-coding-agent"}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
npm install --prefix "$work" --ignore-scripts --no-fund --no-audit \
  typescript@5.9.3 @types/node@22.20.8 @types/vscode@1.100.0

# Resolve Pi's actual declarations without making Pi a VSIX dependency.
mkdir "$work/@earendil-works"
ln -s "$(cd "$pi_root" && pwd)" "$work/@earendil-works/pi-coding-agent"
"$work/node_modules/.bin/tsc" --noEmit --allowJs --checkJs --skipLibCheck \
  --target es2022 --module esnext --moduleResolution bundler --baseUrl "$work" \
  --typeRoots "$work/node_modules/@types" --types node,vscode \
  pi/extensions/pi-ade.ts vscode/pi-ade/*.js
