# Launching the membership ($9.99/month, 7 days free)

Merging this code changes nothing on the live site by itself: GitHub Pages ignores `functions/` and `worker/`, the header's
Join/Account buttons appear only where the gate runs, and the daily posts stay the full list until `wrangler.toml` says
`PAYWALL = "on"`. The steps below switch it on. Do them in order; each one is safe to stop after.

What's already done in Stripe (Dec 16, 2026): account verified, Capital One linked for payouts, product
**Prop Streak Lab Membership**, price `price_1UnW1TFPKgwLp1ekz6R0OesH` ($9.99/month).

## 1. A server for the update runs (about $5-10 a month)

A private repo gets ~2,000-3,000 free GitHub Actions minutes a month; the update chain uses ~40,000. A small server running
GitHub's self-hosted runner costs a flat monthly fee instead.

1. Rent a Linux server: Hetzner Cloud CX22 or a DigitalOcean $6 droplet, **Ubuntu 24.04**, 2 GB RAM or more.
2. Sign in to it (the provider's web console works) and install what the jobs use:
   ```
   sudo apt update && sudo apt install -y python3 python3-pip git ffmpeg curl jq
   curl -fsSL https://dl.google.com/linux/linux_signing_key.pub | sudo gpg --dearmor -o /usr/share/keyrings/google.gpg
   echo "deb [arch=amd64 signed-by=/usr/share/keyrings/google.gpg] http://dl.google.com/linux/chrome/deb/ stable main" | sudo tee /etc/apt/sources.list.d/google-chrome.list
   sudo apt update && sudo apt install -y google-chrome-stable
   ```
3. On GitHub: repo **Settings → Actions → Runners → New self-hosted runner → Linux**. Run the commands it shows on the
   server (download, `./config.sh ...` with the token it gives you; accept the default labels), then install it as a service:
   `sudo ./svc.sh install && sudo ./svc.sh start`. The runner shows **Idle** on that page.
4. A PR (Claude can make it) changes every workflow's `runs-on: ubuntu-24.04` to `runs-on: [self-hosted, linux]` and
   drops `actions/setup-python` where the server's Python 3.12 is enough. Merge it, then watch one "Update NFL data" run finish.

## 2. Resend, for the sign-in emails (free up to 3,000 a month)

1. Sign up at resend.com, **Domains → Add domain** `propstreaklab.com`, and add the DNS records it lists (step 4 moves DNS
   to Cloudflare; add them there if you do that first).
2. **API keys → Create** (sending access) and keep it for step 5.

## 3. Cloudflare: the Worker that serves the site

The site runs as a Cloudflare **Worker** with static assets (`wrangler.toml`, `worker/index.mjs`), not a Pages project:
Pages' Git builds are capped at 500 a month and the bot pushes about 4,300. Instead each update pass sends the committed
site to the Worker (`paywall/deploy.sh`: about a minute, skipped until the secrets below exist, never fails the pass).
It also splits the full picks files (`paywall/cf_build.sh`): Cloudflare serves no file over 25 MiB.

On the Cloudflare account that already runs the Kalshi relay:

1. **Workers plans → Workers Paid ($5/month).** With the gate, every request runs the Worker; the free plan stops at 100,000
   requests a day, the paid one includes 10 million a month.
2. **Workers & Pages → KV → Create namespace** `SUBS` (done Dec 16, 2026: its ID is in `wrangler.toml`).
3. **My Profile → API Tokens → Create Token → "Edit Cloudflare Workers" template**, account: this one, zone: all zones
   (or propstreaklab.com once it's added). Add it as a **GitHub** repo secret `CLOUDFLARE_API_TOKEN`, and the account ID
   (the 32 characters in the dashboard's address, or **Workers & Pages → Account details**) as `CLOUDFLARE_ACCOUNT_ID`.
4. Once this is merged, the next update pass prints `deploy: ok`; the site then loads at
   `https://propstreaklab.<your-subdomain>.workers.dev`, as it does today (the gate is off).

## 4. Move propstreaklab.com to Cloudflare

1. **Add a domain** `propstreaklab.com` (Free plan); Cloudflare copies the current DNS records. At your domain registrar,
   change the nameservers to the two Cloudflare gives you (can take a few hours).
2. In the Worker: **Settings → Domains & Routes → Add → Custom domain** `propstreaklab.com` (and `www.propstreaklab.com`).
   Cloudflare replaces the GitHub Pages records with ones pointing at the Worker.
3. Repo **Settings → Pages**: turn GitHub Pages off once the domain serves from the Worker.

## 5. Secrets (Worker → Settings → Variables and Secrets → Add, type Secret)

| Name | Where it comes from |
|---|---|
| `STRIPE_SECRET_KEY` | Stripe → Developers → API keys → Secret key (`sk_live_...`; use `sk_test_...` to try it first) |
| `STRIPE_WEBHOOK_SECRET` | step 6 |
| `RESEND_API_KEY` | step 2 |
| `SESSION_SECRET` | any long random string (e.g. run `python -c "import secrets;print(secrets.token_urlsafe(48))"`) |
| `WATCHDOG_TOKEN` | another long random string; also add it as a **GitHub** repo secret `WATCHDOG_TOKEN` |

Secrets stay across deploys; the plain variables (`PAYWALL`, the price id) come from `wrangler.toml` on every deploy.

## 6. Stripe settings

1. **Developers → Webhooks → Add endpoint** `https://propstreaklab.com/api/stripe-webhook`, events
   `customer.subscription.created`, `customer.subscription.updated`, `customer.subscription.deleted`. Copy its signing secret
   into `STRIPE_WEBHOOK_SECRET`.
2. **Settings → Billing → Customer portal**: allow cancelling (at the end of the period) and updating the payment method;
   set the Terms link to `https://propstreaklab.com/terms#membership`.
3. **Settings → Public details**: website, support email, and the Terms and Privacy links.
4. Give yourself access: **Product catalog → Coupons → 100% off, forever**, then join with that code on the live site
   (the team dashboard's ads panel reads today.json, which is members only once the gate is on).
5. Optional: **Tax → Stripe Tax**, if you'll collect sales tax (Maryland taxes some digital products; ask your accountant).

## 7. Try it in test mode first

With `sk_test_...` keys and a test webhook secret, while the domain still points at GitHub Pages (so real visitors see no
change), on the `*.workers.dev` address: set `PAYWALL` to `on` by hand in the Worker's **Settings → Variables and Secrets**.
Each pass's deploy puts `wrangler.toml`'s `off` back within about 10 minutes, so set it again if a check runs long. The test-mode
webhook (step 6, in Stripe's test mode) points at `https://propstreaklab.<your-subdomain>.workers.dev/api/stripe-webhook`:

- logged out: `/nba.html` goes to Join; `/nba.json` answers 401; the home page shows two picks and "N more picks"; `/record.html` opens
- Start free trial → card `4242 4242 4242 4242`, any future date, any CVC → back on the site with the boards open
- in another browser: Join → "Email me a sign-in link" → the link signs you in
- Account → cancel in Stripe's page → within 10 minutes the boards lock again

## 8. Switch it on

1. Swap the test keys for live ones (secret key and webhook secret).
2. Merge the PR that sets `PAYWALL = "on"` in `wrangler.toml`. From the next daily post, the email, Discord and Telegram send
   Pick of the Day plus a join link.
3. Last: repo **Settings → General → Change visibility → Private**. Until then the data files can still be read on GitHub.
   Afterwards, check `https://raw.githubusercontent.com/<owner>/FootballPropsFinal/main/today.json` gives 404.

## Turning it off

Set `PAYWALL = "off"` in `wrangler.toml` (in a hurry: the Worker's **Settings → Variables and Secrets**, `PAYWALL` = `off`,
which holds until the next pass's deploy): every page is free again at once.
Memberships keep billing until cancelled in Stripe.
