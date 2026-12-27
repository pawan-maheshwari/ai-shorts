#!/usr/bin/env bash
# Commit files to the stocklab-orderbook branch without touching what is already there (each window and each study
# writes files of its own name). Usage: tools/stocklab_orderbook_publish.sh SRC_DIR DEST_SUBDIR "commit message"
# Runs inside an actions/checkout workspace (its token pushes). Retries when another job pushed first.
set -euo pipefail
SRC="$1"; DEST="$2"; MSG="$3"
[ -d "$SRC" ] && [ -n "$(ls -A "$SRC" 2>/dev/null)" ] || { echo "Nothing to publish from $SRC"; exit 0; }
STAGE="$(mktemp -d)"; cp -r "$SRC"/. "$STAGE"/
git config user.name "stocklab-bot"; git config user.email "actions@github.com"
for attempt in 1 2 3 4 5; do
  if git fetch -q --depth 1 origin stocklab-orderbook 2>/dev/null; then
    git checkout -qf -B stocklab-orderbook FETCH_HEAD
  else
    git checkout -qf --orphan stocklab-orderbook
    git rm -rqf . >/dev/null 2>&1 || true
    printf 'Stock Lab order-book recordings (INDstocks 5-level depth, minute rows) and the order-flow study.\nWritten by stocklab-market-hours.yml and stocklab-orderflow-study.yml. Research only.\n' > README.txt
    git add README.txt
  fi
  mkdir -p "$DEST" && cp -r "$STAGE"/. "$DEST"/
  git add "$DEST"
  if git diff --cached --quiet; then echo "No changes to publish"; exit 0; fi
  git commit -qm "$MSG"
  if git push -q origin HEAD:stocklab-orderbook; then echo "Published to stocklab-orderbook/$DEST"; exit 0; fi
  echo "Push refused (attempt $attempt), retrying on the newest branch head"; sleep $((attempt * 5))
done
echo "Could not publish after 5 attempts"; exit 1
