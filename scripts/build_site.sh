#!/usr/bin/env bash
# Assemble the project site: the studio at the root, the explainer at learn/, the talk at docs/slides/.
# Usage: scripts/build_site.sh OUTPUT_DIR   (needs uv, and Node 20 or newer)
set -euo pipefail

site=$(realpath -m "${1:?Usage: scripts/build_site.sh OUTPUT_DIR}")
cd "$(dirname "$0")/.."
if [[ -e $site ]]; then
  echo "$site already exists" >&2
  exit 1
fi

(cd interactive && npm ci && npm run build && npm run lint && npm run verify:export)
mkdir -p "$site/docs" "$site/src/oci_vision/gallery" "$site/src/oci_vision/viewer/static"
cp -r interactive/out "$site/learn"
cp -r docs/slides "$site/docs/slides"
# The slides point at the repository's own images and fonts.
cp -r src/oci_vision/gallery/images "$site/src/oci_vision/gallery/images"
cp -r src/oci_vision/viewer/static/fonts "$site/src/oci_vision/viewer/static/fonts"
cp docs/images/social.jpg "$site/social.jpg"
uv run --locked oci-vision showcase --demo --output-dir "$site"
touch "$site/.nojekyll"
