// Prop Streak Lab: Kalshi order-book relay (a Cloudflare Worker), for the live Arbitrage page (arbitrage.html).
// Kalshi's public API doesn't let web pages on other sites read it (no CORS), so the page asks this Worker,
// which fetches the same public order book and passes it back with the header browsers need.
//
// Only this is relayed:  GET /orderbook/<KALSHI-MARKET-TICKER>  ->  Kalshi's public /markets/<ticker>/orderbook
// No API key, no account data, nothing else on Kalshi. Only propstreaklab.com (and a local preview) may use it.
// Each order book is reused for 4 seconds, so many visitors watching the same prop cost one request to Kalshi.
//
// Setup: relay/README.md. After you deploy it, put its address in arbitrage.html's KALSHI_RELAY.

const ALLOWED = /^(https:\/\/(www\.)?propstreaklab\.com|http:\/\/localhost(:\d+)?|http:\/\/127\.0\.0\.1(:\d+)?)$/;
const TICKER = /^[A-Z0-9][A-Z0-9.\-]{2,90}$/;
const KALSHI = 'https://api.elections.kalshi.com/trade-api/v2/markets/';
const KEEP_S = 4;

export default {
  async fetch(request, env, ctx) {
    const origin = request.headers.get('Origin') || '';
    const cors = {
      'Access-Control-Allow-Origin': ALLOWED.test(origin) ? origin : 'https://propstreaklab.com',
      'Access-Control-Allow-Methods': 'GET, OPTIONS',
      'Vary': 'Origin',
    };
    if (request.method === 'OPTIONS') return new Response(null, { status: 204, headers: cors });

    const url = new URL(request.url);
    const m = url.pathname.match(/^\/orderbook\/([^/]+)$/);
    const ticker = m ? decodeURIComponent(m[1]) : '';
    if (request.method !== 'GET' || !TICKER.test(ticker)) {
      return new Response('Not found', { status: 404, headers: cors });
    }
    if (origin && !ALLOWED.test(origin)) {
      return new Response('Forbidden', { status: 403, headers: cors });
    }

    const upstream = KALSHI + encodeURIComponent(ticker) + '/orderbook';
    const cache = caches.default;
    const key = new Request(upstream);
    let res = await cache.match(key);
    if (!res) {
      const r = await fetch(upstream, { headers: { Accept: 'application/json', 'User-Agent': 'propstreaklab-relay' } });
      res = new Response(await r.text(), {
        status: r.status,
        headers: { 'Content-Type': 'application/json', 'Cache-Control': `public, max-age=${KEEP_S}` },
      });
      if (r.ok) ctx.waitUntil(cache.put(key, res.clone()));
    }
    const out = new Response(res.body, res);
    for (const [k, v] of Object.entries(cors)) out.headers.set(k, v);
    out.headers.set('Cache-Control', 'no-store');   // the browser always asks again; the Worker's own 4-second copy does the saving
    return out;
  },
};
