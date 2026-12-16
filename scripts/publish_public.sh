#!/usr/bin/env bash
set -euo pipefail
SRC="$HOME/freeshow-automation"
DEST="$HOME/public-export"
PUBLIC_REPO="${1:-Jonathan-materthewaiter/freeshow-automation-public}"

rm -rf "$DEST"; mkdir -p "$DEST"; cd "$DEST"
git init -b main
cp -r "$SRC/backend" "$SRC/frontend" "$SRC/scripts" .
cp "$SRC/README.md" .
cp "$SRC/.gitignore.public" .gitignore
sed -i 's|freeshow-automation\.git|freeshow-automation-public.git|g' README.md

# Sicherheits-Checks
if grep -RIl --exclude=publish_public.sh -E 'GITHUB_TOK''EN=|APP_PA''SS=|SECRET_K''EY=' . ; then echo "STOPP: Secrets im Export!"; exit 1; fi
if find . \( -name '.env' -o -name '*.log' -o -path '*/data/*' -o -path '*/services/*' \) | grep . ; then echo "STOPP: Daten/Logs im Export!"; exit 1; fi

git add .
git commit -m "Open-source release: code only (no data, no secrets, fresh history)"
git remote add origin "git@github.com:${PUBLIC_REPO}.git"
git push -u origin main --force
echo "✅ Veröffentlicht: https://github.com/${PUBLIC_REPO}"
