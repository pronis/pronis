#!/bin/bash
# The second half of the 2026-09-08 relocation, and the half `relocate-sidecars.sh`
# cannot do: the sidecars were COPIED into hai-os, not moved, so the eight old
# directories under ~/Documents/GitHub/ are still on disk AND still configured as
# their own Syncthing folders. Syncthing keeps writing into them, so the other box
# can push stale paths back into a tree the rewrite already fixed.
#
# This removes the eight folder entries from Syncthing's config and leaves the
# directories untouched on disk as a rollback copy. Nothing is deleted.
#
# Done by editing config.xml with the daemon stopped, rather than through the REST
# API: this Syncthing's `cli config folders <id>` has no delete verb, and the API
# route would mean handling the GUI api key.
#
# Idempotent: a second run finds no matching blocks and leaves the daemon alone.
set -eu

CONFIG="${STCONFDIR:-$HOME/.local/state/syncthing}/config.xml"
IDS="hai-context hai-hands hai-research hai-senses hai-surface hai-texting hai-voice EvolveJarvis"
RECORD="$(dirname "$CONFIG")/removed-folders-$(date +%Y%m%d).xml"

[ -f "$CONFIG" ] || { echo "no config at $CONFIG" >&2; exit 1; }

present=""
for id in $IDS; do
  grep -q "^    <folder id=\"$id\" " "$CONFIG" && present="${present}${present:+ }$id"
done
[ -n "$present" ] || { echo "nothing to unshare; already done"; exit 0; }
echo "unsharing: $present"

# Stopped, because Syncthing rewrites config.xml itself on any change and would
# clobber the edit.
was_active=no
systemctl --user is-active --quiet syncthing && was_active=yes
[ "$was_active" = yes ] && systemctl --user stop syncthing

python3 - "$CONFIG" "$RECORD" $present <<'PY'
import sys
config, record, ids = sys.argv[1], sys.argv[2], set(sys.argv[3:])
lines = open(config).readlines()
keep, removed, drop = [], [], None
for line in lines:
    # Only top-level folder blocks: exactly four spaces. The <defaults> template
    # carries an id="" folder at eight spaces and must survive.
    if drop is None and line.startswith('    <folder id="'):
        fid = line.split('"')[1]
        if fid in ids:
            drop = fid
    if drop is not None:
        removed.append(line)
        if line.strip() == "</folder>":
            drop = None
    else:
        keep.append(line)
assert drop is None, "unterminated folder block — config left untouched"
found = {l.split('"')[1] for l in removed if l.startswith('    <folder id="')}
assert found == ids, f"expected {sorted(ids)}, matched {sorted(found)}"
# The record holds no secret: encryptionPassword is empty and device IDs are
# public keys. It is what you paste back to re-share.
open(record, "w").writelines(removed)
open(config, "w").writelines(keep)
print(f"  removed {len(found)} folder blocks, saved to {record}")
PY

[ "$was_active" = yes ] && systemctl --user start syncthing

# Verified against the file rather than the daemon: config.xml is what changed,
# and reading it needs no wait for the daemon to finish coming back up.
echo "== folders remaining in config =="
grep -oP '^    <folder id="\K[^"]+' "$CONFIG" | sed 's/^/  /'
echo "== directories still on disk (rollback copies) =="
for id in $IDS; do
  d="$HOME/Documents/GitHub/$id"
  [ -d "$d" ] && echo "  kept $d"
done
