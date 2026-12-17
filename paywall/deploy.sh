#!/bin/sh
# Sends the site as committed (HEAD) to the Cloudflare Worker (wrangler.toml). update_pass.sh runs it after each push.
# Never fails the pass: anything wrong prints a "deploy:" line and the site keeps the last good version.
# Skipped until the Cloudflare secrets exist (CLOUDFLARE_API_TOKEN, CLOUDFLARE_ACCOUNT_ID: paywall/SETUP.md step 3)
# and wrangler.toml has the SUBS namespace id.
if [ -z "$CLOUDFLARE_API_TOKEN" ] || [ -z "$CLOUDFLARE_ACCOUNT_ID" ]; then
  echo "deploy: skipped (no Cloudflare secrets)"; exit 0
fi
if grep -q "REPLACE_WITH_KV_NAMESPACE_ID" wrangler.toml; then
  echo "deploy: skipped (wrangler.toml has no SUBS namespace id yet)"; exit 0
fi
if ! command -v npx >/dev/null 2>&1; then
  echo "deploy: skipped (Node.js is not installed on this runner)"; exit 0
fi
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
# the committed files only: no logs, caches or files a builder left uncommitted
git archive HEAD | tar -x -C "$stage" || { echo "deploy: failed (git archive)"; exit 0; }
cd "$stage" || exit 0
sh paywall/cf_build.sh || { echo "deploy: failed (see above)"; exit 0; }
if timeout 5m npx --yes wrangler@4 deploy; then
  echo "deploy: ok"
else
  echo "deploy: failed (wrangler)"
fi
exit 0
