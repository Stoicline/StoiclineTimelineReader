#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
[[ "$(uname -sm)" == "Darwin arm64" ]]
out="${STOIC_DIST:?Set STOIC_DIST to a fresh non-synced build directory}"
name=StoiclineTimelineReader-V1.6-Beta1-macOS-arm64
release="$out/$name"
mkdir "$release"
ditto --norsrc --noextattr "$out/dist/StoiclineTimelineReader.app" "$release/StoiclineTimelineReader.app"
cp packaging/玩家说明.txt "$release/"
python packaging/notices.py "$release/Notices"
codesign --verify --deep --strict "$release/StoiclineTimelineReader.app"
ditto -c -k --keepParent --norsrc --noextattr "$release" "$out/$name.zip"
shasum -a 256 "$out/$name.zip"
