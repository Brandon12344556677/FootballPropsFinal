// The membership gate's shared code, used by the gate and /api/ handlers in functions/ (run by worker/index.mjs) and tested by
// paywall/gate.test.mjs (node --test paywall/*.test.mjs). No packages: Web Crypto and fetch only, as on Cloudflare.
//
// Who gets in:
//   - a FREE path (the allow-list below): everyone. Anything not on it is members only, so a new
//     generated file is paid by default.
//   - a member: the signed session cookie (psl_s) says the Stripe subscription is active or trialing.
//     The cookie carries the status it last read from KV and when; past RECHECK_S the gate reads KV
//     again and re-signs the cookie, so a cancelled membership locks within about 10 minutes.
//   - the site's own checks (watchdog.py, site_checks.py, dashboard_check.py): header X-PSL-Check, or
//     ?psl_check= on a page (headless Chrome can't send headers), equal to the WATCHDOG_TOKEN secret.
//   - PAYWALL other than "on" (a Pages variable): the gate is off and every path is free.

export const COOKIE = 'psl_s';
export const SESSION_DAYS = 30;
export const RECHECK_S = 600;          // re-read the subscription status from KV after 10 minutes
export const LIVE = new Set(['active', 'trialing']);
export const LOGIN_TTL_S = 900;        // a sign-in link works for 15 minutes, once

// Pages, compared after dropping ".html" and a trailing "/index" (Cloudflare serves /record.html as /record).
const FREE_PAGES = new Set(['/', '/record', '/methodology', '/terms', '/privacy', '/cookies', '/offline', '/join']);
const FREE_FILES = new Set([
  '/record.json', '/botd.json', '/today_free.json', '/app.js', '/app.css', '/sw.js', '/fonts.css',
  '/site.webmanifest', '/robots.txt', '/sitemap.xml', '/favicon.ico', '/favicon.svg', '/apple-touch-icon.png',
  '/icon-192.png', '/icon-512.png', '/polymarket-qr.svg', '/polymarket-squad-qr.svg', '/LICENSE-lucide-icons.txt',
]);
const FREE_PREFIXES = ['/api/', '/guides/', '/og/', '/p/', '/fonts/', '/start/', '/ig/', '/team/', '/tiktok/'];
const FREE_RE = [
  /^\/(christmas|halloween|thanksgiving)\.(css|js)$/,   // seasonal themes every page loads
  /^\/[0-9a-f]{32}\.txt$/,                              // site-ownership verification files
];

export function pagePath(p) {
  let q = p.replace(/\/{2,}/g, '/');
  if (q.endsWith('.html')) q = q.slice(0, -5);
  if (q.endsWith('/index')) q = q.slice(0, -5);
  return q || '/';
}

export function isFree(path) {
  if (FREE_FILES.has(path) || FREE_PAGES.has(pagePath(path))) return true;
  if (FREE_PREFIXES.some(p => path.startsWith(p))) return true;
  return FREE_RE.some(r => r.test(path));
}

// A request for a page (sent to /join) rather than a file (answered 401).
export function wantsPage(path, accept) {
  return !/\.[a-z0-9]+$/i.test(pagePath(path)) || path.endsWith('.html') || /text\/html/.test(accept || '');
}

// ---- base64url and HMAC ----
const enc = new TextEncoder();
const b64u = buf => {
  let s = ''; for (const b of new Uint8Array(buf)) s += String.fromCharCode(b);
  return btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
};
const unb64u = s => {
  const t = atob(s.replace(/-/g, '+').replace(/_/g, '/') + '==='.slice((s.length + 3) % 4));
  return Uint8Array.from(t, c => c.charCodeAt(0));
};
async function hmac(secret, data) {
  const key = await crypto.subtle.importKey('raw', enc.encode(secret), {name: 'HMAC', hash: 'SHA-256'}, false, ['sign']);
  return new Uint8Array(await crypto.subtle.sign('HMAC', key, enc.encode(data)));
}
function sameBytes(a, b) {
  if (a.length !== b.length) return false;
  let d = 0; for (let i = 0; i < a.length; i++) d |= a[i] ^ b[i];
  return d === 0;
}
const hex = bytes => [...bytes].map(b => b.toString(16).padStart(2, '0')).join('');

// ---- the session cookie: {e: email, s: status, t: checked (s), x: expires (s)} ----
export async function signSession(secret, sess) {
  const body = b64u(enc.encode(JSON.stringify(sess)));
  return body + '.' + b64u(await hmac(secret, body));
}

export async function readSession(secret, value, now = Date.now() / 1000) {
  if (!secret || !value || !value.includes('.')) return null;
  const [body, sig] = value.split('.', 2);
  let ok = false;
  try { ok = sameBytes(unb64u(sig), await hmac(secret, body)); } catch { return null; }
  if (!ok) return null;
  let s; try { s = JSON.parse(new TextDecoder().decode(unb64u(body))); } catch { return null; }
  return s && typeof s.e === 'string' && s.x > now ? s : null;
}

export function cookieHeader(value, maxAge = SESSION_DAYS * 86400) {
  return `${COOKIE}=${value}; Path=/; Max-Age=${maxAge}; HttpOnly; Secure; SameSite=Lax`;
}

export function getCookie(request, name = COOKIE) {
  const m = (request.headers.get('Cookie') || '').match(new RegExp('(?:^|;\\s*)' + name + '=([^;]+)'));
  return m ? m[1] : null;
}

export const normEmail = e => String(e || '').trim().toLowerCase();
export const validEmail = e => /^[^\s@]{1,64}@[^\s@]{1,255}\.[a-z]{2,}$/i.test(e) && e.length <= 254;

// ---- Stripe ----
// Stripe-Signature: "t=<unix>,v1=<hex HMAC of `${t}.${body}`>[,v1=...]"; tolerance 5 minutes.
export async function stripeSignatureOk(secret, header, body, now = Date.now() / 1000, tolerance = 300) {
  if (!secret || !header) return false;
  const parts = header.split(',').map(p => p.split('=', 2));
  const t = Number((parts.find(p => p[0] === 't') || [])[1]);
  const sigs = parts.filter(p => p[0] === 'v1').map(p => p[1]);
  if (!t || !sigs.length || Math.abs(now - t) > tolerance) return false;
  const want = hex(await hmac(secret, `${t}.${body}`));
  return sigs.some(s => s.length === want.length && sameBytes(enc.encode(s), enc.encode(want)));
}

// Stripe's REST API takes form-encoded bodies with bracketed keys: {a: {b: 1}} -> a[b]=1.
export function form(obj, prefix = '', out = new URLSearchParams()) {
  for (const [k, v] of Object.entries(obj)) {
    const key = prefix ? `${prefix}[${k}]` : k;
    if (v === undefined || v === null) continue;
    if (typeof v === 'object') form(v, key, out); else out.append(key, String(v));
  }
  return out;
}

export async function stripe(env, method, path, params) {
  const r = await fetch('https://api.stripe.com/v1' + path, {
    method,
    headers: {Authorization: `Bearer ${env.STRIPE_SECRET_KEY}`,
              ...(params && method !== 'GET' ? {'Content-Type': 'application/x-www-form-urlencoded'} : {})},
    body: params && method !== 'GET' ? form(params).toString() : undefined,
  });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(`Stripe ${method} ${path}: ${r.status} ${(j.error && j.error.message) || ''}`);
  return j;
}

// ---- membership records in KV (binding SUBS) ----
//   "m:<email>" -> {s: status, c: customer id, u: updated (s)}     "c:<customer id>" -> email
export async function getMember(env, email) {
  const v = await env.SUBS.get('m:' + normEmail(email));
  return v ? JSON.parse(v) : null;
}

export async function putMember(env, email, status, customer) {
  const e = normEmail(email);
  if (!e) return;
  await env.SUBS.put('m:' + e, JSON.stringify({s: status, c: customer || null, u: Math.floor(Date.now() / 1000)}));
  if (customer) await env.SUBS.put('c:' + customer, e);
}

// A new session cookie for an email, with its current status.
export async function newSession(env, email, status) {
  const now = Math.floor(Date.now() / 1000);
  return signSession(env.SESSION_SECRET, {e: normEmail(email), s: status, t: now, x: now + SESSION_DAYS * 86400});
}

export const randomToken = () => hex(crypto.getRandomValues(new Uint8Array(24)));

// Only same-site paths as a place to return to after joining or signing in.
export const safeNext = n => (typeof n === 'string' && /^\/(?!\/)[^\s\\]*$/.test(n) ? n : '/');

export const redirect = (to, headers = {}) => new Response(null, {status: 303, headers: {Location: to, ...headers}});
export const json = (obj, status = 200, headers = {}) =>
  new Response(JSON.stringify(obj), {status, headers: {'Content-Type': 'application/json', 'Cache-Control': 'no-store', ...headers}});
