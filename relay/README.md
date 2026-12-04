# Kalshi relay for the live Arbitrage page

Kalshi's public order books can't be read straight from a web page on another site, so the live
Arbitrage page (`arbitrage.html`) reads them through this small Cloudflare Worker (`kalshi-relay.js`).
It only fetches Kalshi's public order book for one market at a time, only for propstreaklab.com, and
keeps each answer for 4 seconds so many visitors watching the same prop cost Kalshi one request.

Polymarket US allows pages to read it directly, so it needs no relay.

## Set it up (about 5 minutes, free)

1. Make a free account at https://dash.cloudflare.com/sign-up (any email; no card needed for Workers' free plan).
2. In the dashboard: **Compute (Workers) → Workers & Pages → Create → Create Worker** (the "Hello World" starter).
   Name it `kalshi-relay` and press **Deploy**.
3. Press **Edit code**, delete what's there, paste the whole of `kalshi-relay.js`, and press **Deploy** again.
4. Copy the Worker's address, shown at the top: it looks like `https://kalshi-relay.<your-name>.workers.dev`.
5. Check it: open `https://kalshi-relay.<your-name>.workers.dev/orderbook/KXNBAPTS-26DEC03CLECHI-CLEDMITCHELL45-30`
   in a browser. You should see some JSON (`"orderbook_fp"`), or `{"error":...}` for a market that has closed. Both mean it works.
6. Put that address in `arbitrage.html` (the line `const KALSHI_RELAY = '';`) in a PR, or send it to Claude to do.

## Limits

The free plan allows 100,000 requests a day. The page checks at most 12 props every 20 seconds while it's on
screen, and pauses after 10 minutes until the visitor presses Resume, so a visitor costs at most ~36 requests a
minute (fewer when several watch at once). If the limit is ever reached, the Worker answers with an error for the rest
of the day and the page falls back to the update-every-10-minutes results, which keep working regardless.
