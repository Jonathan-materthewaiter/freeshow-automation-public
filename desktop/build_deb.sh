#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
VERSION=0.2.1
OUTPUT=${1:-"$ROOT/dist/freeshow-sync-test_${VERSION}_all.deb"}
STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT HUP INT TERM
export SOURCE_DATE_EPOCH=${SOURCE_DATE_EPOCH:-1797811200}
APP="$STAGE/usr/lib/freeshow-sync-test"
mkdir -p "$STAGE/DEBIAN" "$APP/desktop" "$APP/backend" "$APP/scripts" "$STAGE/usr/bin" "$STAGE/usr/share/applications"
install -m 644 "$ROOT/desktop/app.py" "$ROOT/desktop/event_list.py" "$ROOT/desktop/launcher.py" "$ROOT/desktop/qr.py" "$ROOT/desktop/make_test_source.py" "$APP/desktop/"
install -m 644 "$ROOT/backend/export_history.py" "$ROOT/backend/github_beta.py" "$APP/backend/"
install -m 644 "$ROOT/scripts/freeshow_sync.py" "$APP/scripts/"
PYTHONPATH="$ROOT" PYTHONDONTWRITEBYTECODE=1 python3 "$ROOT/desktop/make_test_source.py" "$APP/desktop/source"
# The sample publisher normally records wall-clock time; normalize the bundled fixture for deterministic builds.
python3 - "$APP/desktop/source/manifest.json" <<'PY'
import json, os, sys
from datetime import datetime, timezone
from pathlib import Path
path = Path(sys.argv[1])
manifest = json.loads(path.read_text())
for event in manifest['events'].values():
    for version in event['versions']:
        version['published_at'] = datetime.fromtimestamp(int(os.environ['SOURCE_DATE_EPOCH']), timezone.utc).isoformat()
path.write_text(json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(',', ':')))
PY
rm -f "$APP/desktop/source/.manifest.lock"
chmod -R a+rX "$APP"
cat > "$STAGE/DEBIAN/control" <<EOF
Package: freeshow-sync-test
Version: $VERSION
Section: utils
Priority: optional
Architecture: all
Depends: python3, python3-gi, gir1.2-gtk-4.0, libqrencode4, iproute2, git, openssh-client
Maintainer: FreeShow Automation Test <codex@freeshow-planer.local>
Description: Mobile FreeShow Sync test application
 GTK desktop client with fictional approved services and local FreeShow API sync.
EOF
cat > "$STAGE/usr/bin/freeshow-sync-test" <<'EOF'
#!/bin/sh
SCRIPT_ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/../lib/freeshow-sync-test" && pwd)
exec /usr/bin/python3 "$SCRIPT_ROOT/desktop/app.py" "$@"
EOF
chmod 755 "$STAGE/usr/bin/freeshow-sync-test"
cat > "$STAGE/usr/share/applications/org.freeshow.SyncTest.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=FreeShow Sync (Test)
Comment=Synthetische Gottesdienste synchronisieren und in FreeShow öffnen
Exec=freeshow-sync-test
Icon=document-send
Terminal=false
Categories=Utility;
StartupNotify=true
EOF
find "$STAGE" -exec touch -h -d "@$SOURCE_DATE_EPOCH" {} +
mkdir -p "$(dirname -- "$OUTPUT")"
dpkg-deb --root-owner-group --build "$STAGE" "$OUTPUT"
