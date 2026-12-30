#!/usr/bin/env bash
set -euo pipefail
[[ -f tiktok_videos.db ]] || exit 0
git add -- tiktok_videos.db
if ! git diff --cached --quiet -- tiktok_videos.db; then
  git commit -m 'Checkpoint cartoon episode state [skip ci]' -- tiktok_videos.db
  git push origin HEAD:main
fi
