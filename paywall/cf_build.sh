#!/bin/sh
# Run by paywall/deploy.sh in its copy of the repo, before the Worker deploy (never in the repo itself: it deletes files).
# Cloudflare refuses any static file over 25 MiB. The full picks files are the builders' own record and
# outgrew that (nba_picks.json passed 40 MB in Dec 2026); the boards load build_today.write_parts'
# <base>_part1..N.json instead (the update pass commits them). A copy that has none yet (a branch before
# its first pass) splits them here. Each full file is then left out of the deploy, and any file still over the
# limit stops the deploy with its name, rather than a vague Cloudflare error.
set -e
python3 - <<'PY'
import glob, json, os
import build_today
for f in ["picks.json"] + sorted(glob.glob("*_picks.json")):
    if os.path.exists(f) and not os.path.exists(f[:-5] + "_part1.json"):
        with open(f, encoding="utf-8") as fh:
            print(f"split {f}: {build_today.write_parts(f, json.load(fh))} part(s)")
PY
for part in picks_part1.json *_picks_part1.json; do
  [ -f "$part" ] || continue
  full="${part%_part1.json}.json"
  if [ -f "$full" ]; then rm -f "$full"; echo "left out $full (the board loads ${part%1.json}N.json)"; fi
done
big=$(find . -path ./.git -prune -o -type f -size +25M -print)
if [ -n "$big" ]; then
  echo "Over Cloudflare's 25 MiB file limit:"; echo "$big"; exit 1
fi
echo "deploy ok: no file over 25 MiB"
