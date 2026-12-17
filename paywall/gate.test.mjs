// node --test paywall/*.test.mjs   (Node 18+: Web Crypto and fetch built in)
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {isFree, wantsPage, signSession, readSession, stripeSignatureOk, form, safeNext, pagePath} from './gate.mjs';
import {onRequest} from '../functions/_middleware.js';

test('free pages and files', () => {
  for (const p of ['/', '/index.html', '/record.html', '/record', '/methodology.html', '/terms.html', '/privacy.html',
                   '/cookies.html', '/join', '/join.html', '/record.json', '/botd.json', '/today_free.json', '/app.js',
                   '/sw.js', '/guides/', '/guides/what-is-a-player-prop.html', '/og/home.png', '/p/nba/x.html',
                   '/team/', '/team/stats.enc', '/fonts/inter-latin-wght-normal.woff2', '/christmas.css',
                   '/api/me', '/tiktok/2026-12-16/1.jpg', '/start/', '/0c458d186b9ad4232ca6684f6709bf94.txt'])
    assert.ok(isFree(p), p);
});

test('paid pages and data', () => {
  for (const p of ['/nfl.html', '/nba', '/nba.html', '/nhl.json', '/today.json', '/search.json', '/data.json',
                   '/slate.json', '/nba_picks.json', '/players/', '/players/nba/x.html', '/games/', '/best/nfl.html',
                   '/arbitrage.html', '/arbs.json', '/soccer_players.json', '/paywall/gate.mjs', '/health.json'])
    assert.ok(!isFree(p), p);
});

test('page or file', () => {
  assert.ok(wantsPage('/nba.html'));
  assert.ok(wantsPage('/nba'));
  assert.ok(wantsPage('/players/'));
  assert.ok(!wantsPage('/nba.json', '*/*'));
  assert.equal(pagePath('/guides/index.html'), '/guides/');
});

test('session cookie: signed, tamper-proof, expires', async () => {
  const now = 1_800_000_000;
  const v = await signSession('k', {e: 'a@b.co', s: 'active', t: now, x: now + 100});
  assert.deepEqual((await readSession('k', v, now)).e, 'a@b.co');
  assert.equal(await readSession('other', v, now), null);
  assert.equal(await readSession('k', v, now + 101), null);
  const [b, s] = v.split('.');
  const forged = Buffer.from(JSON.stringify({e: 'x@y.co', s: 'active', t: now, x: now + 100})).toString('base64url');
  assert.equal(await readSession('k', forged + '.' + s, now), null);
  assert.equal(await readSession('k', b + '.AAAA', now), null);
  assert.equal(await readSession('k', 'garbage', now), null);
});

test('Stripe webhook signature', async () => {
  const {createHmac} = await import('node:crypto');
  const body = '{"type":"customer.subscription.updated"}', t = 1_800_000_000;
  const sig = createHmac('sha256', 'whsec_test').update(`${t}.${body}`).digest('hex');
  assert.ok(await stripeSignatureOk('whsec_test', `t=${t},v1=${sig}`, body, t + 10));
  assert.ok(await stripeSignatureOk('whsec_test', `t=${t},v1=deadbeef,v1=${sig}`, body, t));
  assert.ok(!(await stripeSignatureOk('whsec_test', `t=${t},v1=${sig}`, body + ' ', t)));
  assert.ok(!(await stripeSignatureOk('whsec_test', `t=${t},v1=${sig}`, body, t + 301)));   // too old
  assert.ok(!(await stripeSignatureOk('whsec_other', `t=${t},v1=${sig}`, body, t)));
});

test("Stripe's bracketed form encoding", () => {
  assert.equal(form({mode: 'subscription', line_items: {0: {price: 'p', quantity: 1}}, x: undefined}).toString(),
               'mode=subscription&line_items%5B0%5D%5Bprice%5D=p&line_items%5B0%5D%5Bquantity%5D=1');
});

test('return paths stay on this site', () => {
  assert.equal(safeNext('/nba.html?x=1'), '/nba.html?x=1');
  for (const bad of ['//evil.com', 'https://evil.com', '/\\evil.com', '', null, 'nba.html']) assert.equal(safeNext(bad), '/');
});

// ---- the middleware end to end, with a fake KV and asset server ----
const ENV = (over = {}) => {
  const kv = new Map();
  return {PAYWALL: 'on', SESSION_SECRET: 's3cret', WATCHDOG_TOKEN: 'wd',
          SUBS: {get: async k => kv.get(k) ?? null, put: async (k, v) => kv.set(k, v), delete: async k => kv.delete(k)},
          ASSETS: {fetch: async r => new Response('asset ' + new URL(r.url).pathname)}, _kv: kv, ...over};
};
const run = async (path, env, headers = {}) => {
  const request = new Request('https://propstreaklab.com' + path, {headers});
  return onRequest({request, env, next: async () => new Response('page ' + path)});
};

test('gate: visitors', async () => {
  const env = ENV();
  assert.equal((await run('/', env)).status, 200);
  let r = await run('/nba.html', env, {Accept: 'text/html'});
  assert.equal(r.status, 302);
  assert.equal(r.headers.get('Location'), '/join?next=%2Fnba.html');
  assert.equal((await run('/nba.json', env)).status, 401);
  r = await run('/today.json', env);
  assert.equal(await r.text(), 'asset /today_free.json');
});

test('gate: members, lapsed members, checks, off switch', async () => {
  const env = ENV();
  const now = Math.floor(Date.now() / 1000);
  const ok = await signSession('s3cret', {e: 'm@x.co', s: 'trialing', t: now, x: now + 999});
  assert.equal(await (await run('/today.json', env, {Cookie: 'psl_s=' + ok})).text(), 'page /today.json');
  assert.equal((await run('/nba.json', env, {Cookie: 'psl_s=' + ok})).status, 200);
  // a stale cookie is re-checked against KV: cancelled locks
  env._kv.set('m:m@x.co', JSON.stringify({s: 'canceled', c: 'cus_1'}));
  const stale = await signSession('s3cret', {e: 'm@x.co', s: 'active', t: now - 700, x: now + 999});
  const r = await run('/nba.json', env, {Cookie: 'psl_s=' + stale});
  assert.equal(r.status, 401);
  assert.match(r.headers.get('Set-Cookie'), /^psl_s=/);
  assert.equal((await run('/nba.json', env, {'X-PSL-Check': 'wd'})).status, 200);
  assert.equal((await run('/nba.json', env, {'X-PSL-Check': 'nope'})).status, 401);
  assert.match((await run('/nba.html?psl_check=wd', env)).headers.get('Set-Cookie'), /Max-Age=900/);
  assert.equal((await run('/nba.json', ENV({PAYWALL: 'off'}))).status, 200);
});

test('every file the free pages load is free', () => {
  // index.html, record.html and join.html must not need a paid file to draw (today.json is swapped for the teaser)
  for (const page of ['index.html', 'join.html']) {
    const html = readFileSync(new URL('../' + page, import.meta.url), 'utf8');
    for (const [, f] of html.matchAll(/(?:fetch|get)\(\s*'([a-z_]+\.json)'/g))
      assert.ok(isFree('/' + f) || ['today.json', 'search.json', 'arbs.json'].includes(f), `${page} loads ${f}`);
  }
});

// ---- the Worker (worker/index.mjs): the gate in front, then /api/ routes or the static file ----
test('worker: routes /api/ and serves files through the gate', async () => {
  const {default: worker, API} = await import('../worker/index.mjs');
  const {readdirSync} = await import('node:fs');
  const files = readdirSync(new URL('../functions/api/', import.meta.url)).filter(f => f.endsWith('.js')).map(f => f.slice(0, -3));
  assert.deepEqual(Object.keys(API).sort(), files.sort());          // a new handler file must be routed too
  const ctx = {waitUntil() {}};
  const get = (path, env, init = {}) => worker.fetch(new Request('https://propstreaklab.com' + path, init), env, ctx);
  let env = ENV({PAYWALL: 'off'});
  assert.equal(await (await get('/nba.html', env)).text(), 'asset /nba.html');      // off: every file, no gate
  assert.deepEqual(await (await get('/api/me', env)).json(), {paywall: false, member: true});
  env = ENV();
  assert.equal(await (await get('/api/me', env)).json().then(j => j.member), false);
  assert.equal((await get('/api/nope', env)).status, 404);
  assert.equal((await get('/api/portal', env, {method: 'DELETE'})).status, 405);
  assert.equal((await get('/nba.json', env)).status, 401);
  assert.equal(await (await get('/record.json', env)).text(), 'asset /record.json');
});

// ---- coming back from Stripe Checkout (functions/api/welcome.js): signs in once, within a day ----
test('welcome: the checkout return link works once and expires', async () => {
  const {onRequestGet: welcome, WELCOME_MAX_AGE_S} = await import('../functions/api/welcome.js');
  const now = Math.floor(Date.now() / 1000);
  let created = now - 60, calls = 0;
  const realFetch = globalThis.fetch;
  globalThis.fetch = async () => { calls++; return new Response(JSON.stringify({status: 'complete', created,
    customer: 'cus_1', customer_details: {email: 'M@x.co'}, subscription: {status: 'trialing'}})); };
  try {
    const env = ENV();
    const go = id => welcome({request: new Request(`https://propstreaklab.com/api/welcome?session_id=${id}&next=%2Fnba`), env});
    let r = await go('cs_live_a');
    assert.equal(r.headers.get('Location'), '/nba');
    assert.match(r.headers.get('Set-Cookie'), /^psl_s=/);
    assert.equal(JSON.parse(env._kv.get('m:m@x.co')).s, 'trialing');
    r = await go('cs_live_a');                                   // the same link again: no sign-in, no Stripe call
    assert.equal(r.headers.get('Location'), '/join?error=link#signin');
    assert.equal(r.headers.get('Set-Cookie'), null);
    assert.equal(calls, 1);
    created = now - WELCOME_MAX_AGE_S - 60;                      // a checkout older than a day
    r = await go('cs_live_b');
    assert.equal(r.headers.get('Location'), '/join?error=link#signin');
    assert.equal(r.headers.get('Set-Cookie'), null);
    assert.equal((await go('not-a-session')).headers.get('Location'), '/join');
  } finally { globalThis.fetch = realFetch; }
});
