// The Cloudflare Worker that serves propstreaklab.com: the static site (wrangler.toml [assets]) behind the membership gate.
// The gate (functions/_middleware.js) and the /api/ handlers (functions/api/*.js) are written as Pages Functions;
// this file gives them the same context ({request, env, next, params, waitUntil}) so they run unchanged.
// Deployed by paywall/deploy.sh at the end of every update pass (a Worker has no monthly deploy cap, Pages' Git builds do).
import {onRequest as gate} from '../functions/_middleware.js';
import * as checkout from '../functions/api/checkout.js';
import * as login from '../functions/api/login.js';
import * as me from '../functions/api/me.js';
import * as portal from '../functions/api/portal.js';
import * as stripeWebhook from '../functions/api/stripe-webhook.js';
import * as verify from '../functions/api/verify.js';
import * as welcome from '../functions/api/welcome.js';

export const API = {checkout, login, me, portal, 'stripe-webhook': stripeWebhook, verify, welcome};

const jsonError = (msg, status) => new Response(JSON.stringify({error: msg}), {status,
  headers: {'Content-Type': 'application/json', 'Cache-Control': 'no-store'}});

// what Pages would have done after the middleware: an /api/ route, else the static file
export async function serve(request, env, ctx) {
  const m = new URL(request.url).pathname.match(/^\/api\/([a-z-]+)\/?$/);
  if (!m) return env.ASSETS.fetch(request);
  const mod = API[m[1]];
  if (!mod) return jsonError('not found', 404);
  const verb = request.method.charAt(0) + request.method.slice(1).toLowerCase();   // GET -> Get
  const handler = mod['onRequest' + verb] || mod.onRequest;
  if (!handler) return jsonError('method not allowed', 405);
  return handler({request, env, params: {}, waitUntil: p => ctx && ctx.waitUntil(p), next: () => env.ASSETS.fetch(request)});
}

export default {
  async fetch(request, env, ctx) {
    return gate({request, env, params: {}, waitUntil: p => ctx && ctx.waitUntil(p), next: () => serve(request, env, ctx)});
  },
};
