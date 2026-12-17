// Runs before every request on propstreaklab.com (the Cloudflare Worker in worker/index.mjs). The rules are in paywall/gate.mjs.
import {RECHECK_S, LIVE, isFree, wantsPage, readSession, signSession, cookieHeader, getCookie,
        getMember, safeNext} from '../paywall/gate.mjs';

export async function onRequest(ctx) {
  const {request, env, next} = ctx;
  const url = new URL(request.url);
  const path = decodeURIComponent(url.pathname);
  const noStore = res => { const r = new Response(res.body, res); r.headers.set('Cache-Control', 'private, no-store'); return r; };

  if (env.PAYWALL !== 'on') return next();
  // every page the gate serves says so (<meta name="psl-gate">), so app.js asks /api/me only where it exists
  // (first in <head>, so it is there before any script runs)
  const mark = res => (/text\/html/.test(res.headers.get('Content-Type') || '') && typeof HTMLRewriter !== 'undefined')
    ? new HTMLRewriter().on('head', {element: e => e.prepend('<meta name="psl-gate" content="on">', {html: true})}).transform(res)
    : res;
  const page = async () => mark(await next());

  // the site's own checks
  const tok = env.WATCHDOG_TOKEN;
  if (tok && (request.headers.get('X-PSL-Check') === tok || url.searchParams.get('psl_check') === tok)) {
    const res = await page();
    if (url.searchParams.get('psl_check') !== tok) return res;
    // a headless browser: a short check session, so the page's own data requests get in too
    const now = Math.floor(Date.now() / 1000);
    const v = await signSession(env.SESSION_SECRET, {e: 'site-check', s: 'active', t: now, x: now + 900});
    const r = new Response(res.body, res);
    r.headers.append('Set-Cookie', cookieHeader(v, 900));
    return r;
  }

  // who is asking
  let sess = await readSession(env.SESSION_SECRET, getCookie(request));
  let setCookie = null;
  const now = Math.floor(Date.now() / 1000);
  if (sess && sess.e !== 'site-check' && now - sess.t > RECHECK_S) {
    const m = await getMember(env, sess.e).catch(() => null);
    if (m) {           // KV unreachable or no record: keep the cookie's status until the next check
      sess = {...sess, s: m.s, t: now};
      setCookie = cookieHeader(await signSession(env.SESSION_SECRET, sess), sess.x - now);
    }
  }
  const member = !!(sess && LIVE.has(sess.s));
  const withCookie = res => {
    if (!setCookie) return res;
    const r = new Response(res.body, res); r.headers.append('Set-Cookie', setCookie); return r;
  };

  // the home page's feed: members get the full today.json, everyone else the teaser
  if (path === '/today.json' && !member) {
    const u = new URL(url); u.pathname = '/today_free.json';
    return withCookie(noStore(await env.ASSETS.fetch(new Request(u, request))));
  }

  if (isFree(path)) return withCookie(await page());
  if (member) return withCookie(noStore(await page()));

  if (wantsPage(path, request.headers.get('Accept')) && request.method === 'GET')
    return withCookie(new Response(null, {status: 302, headers: {
      Location: '/join?next=' + encodeURIComponent(safeNext(url.pathname + url.search)), 'Cache-Control': 'no-store'}}));
  return withCookie(new Response(JSON.stringify({error: 'members only', join: '/join'}), {status: 401,
    headers: {'Content-Type': 'application/json', 'Cache-Control': 'no-store'}}));
}
