// GET /api/welcome?session_id=...: Stripe Checkout sends a new member here. Reads the finished checkout from
// Stripe (so it doesn't wait for the webhook), records the membership and signs the member in.
// The link works once, and only within a day of the checkout: it sits in the browser's history, so without this anyone
// who later found it could sign in as that member. A used or old link goes to the join page's "Email me a sign-in link".
import {stripe, putMember, newSession, cookieHeader, redirect, safeNext} from '../../paywall/gate.mjs';

export const WELCOME_MAX_AGE_S = 25 * 3600;   // a Checkout page is open for at most 24 hours, plus an hour to come back
const USED_TTL_S = 2 * 86400;                 // remembered past that age limit, so a used link never works again

export async function onRequestGet({request, env}) {
  const u = new URL(request.url);
  const id = u.searchParams.get('session_id') || '';
  const next = safeNext(u.searchParams.get('next'));
  if (!/^cs_[A-Za-z0-9_]+$/.test(id)) return redirect('/join');
  const used = 'w:' + id;
  if (await env.SUBS.get(used)) return redirect('/join?error=link#signin');
  try {
    const s = await stripe(env, 'GET', `/checkout/sessions/${id}?expand[]=subscription`);
    const email = (s.customer_details && s.customer_details.email) || s.customer_email;
    const status = s.subscription && s.subscription.status;
    if (s.status !== 'complete' || !email || !status) return redirect('/join?error=checkout');
    if (!(s.created > Date.now() / 1000 - WELCOME_MAX_AGE_S)) return redirect('/join?error=link#signin');
    await env.SUBS.put(used, '1', {expirationTtl: USED_TTL_S});
    await putMember(env, email, status, s.customer);
    return redirect(next === '/' ? '/?welcome=1' : next, {'Set-Cookie': cookieHeader(await newSession(env, email, status))});
  } catch (e) {
    console.log(String(e));
    return redirect('/join?error=checkout');
  }
}
