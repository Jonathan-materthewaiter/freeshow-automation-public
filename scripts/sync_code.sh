#!/usr/bin/env bash
set -euo pipefail
SRC="$HOME/freeshow-automation"
PUB="$HOME/freeshow-code-public"
MSG="${1:-Code-Update}"

[ -d "$PUB/.git" ] || { echo "FEHLER: $PUB ist kein Git-Repo. Erst klonen."; exit 1; }

# 1) Whitelist-Kopie: NUR Code, niemals Daten
rm -rf "$PUB/backend" "$PUB/frontend" "$PUB/scripts"
cp -r "$SRC/backend" "$SRC/frontend" "$SRC/scripts" "$PUB/"
cp "$SRC/README.md" "$PUB/README.md"
cp "$SRC/.gitignore.public" "$PUB/.gitignore"

# 2) Namen des privaten Repos im Public-Code durch Platzhalter ersetzen
python3 - "$PUB" << 'PY'
import pathlib, re, sys
pub = pathlib.Path(sys.argv[1])
priv = 'DEIN-USER/dein-privates-repo'
pubrepo = priv + '-public'
for f in pub.rglob('*'):
    if not f.is_file() or f.suffix not in ('.py', '.sh', '.md', '.html'):
        continue
    t = f.read_text(encoding='utf-8')
    if f.name == 'README.md':
        t = t.replace(priv + '.git', pubrepo + '.git').replace(priv + '/issues', pubrepo + '/issues')
    t = re.sub(re.escape(priv) + r'(?!-public)', 'DEIN-USER/dein-privates-repo', t)
    f.write_text(t, encoding='utf-8')
PY

# 3) Wächter: keine Secrets, keine Daten/Logs
cd "$PUB"
if grep -RIl --exclude=sync_code.sh --exclude=publish_public.sh -E 'GITHUB_TOK''EN=|APP_PA''SS=|SECRET_K''EY=' . ; then echo "STOPP: Secrets im Public-Tree!"; exit 1; fi
if find . -path ./.git -prune -o \( -name '.env' -o -name '*.log' -o -path '*/data/*' -o -path '*/services/*' \) -print | grep . ; then echo "STOPP: Daten/Logs im Public-Tree!"; exit 1; fi

# 4) Normaler Commit + Push (KEIN Force, History wächst)
git add -A
if git diff --cached --quiet; then echo "Keine Code-Änderungen – nichts zu tun."; exit 0; fi
git commit -m "$MSG"
git push origin main
echo "✅ Öffentliche Code-History aktualisiert: $MSG"
