// GET /api/welcome?session_id=...: Stripe Checkout sends a new member here. Reads the finished checkout from
// Stripe (so it doesn't wait for the webhook), records the membership and signs the member in.
import {stripe, putMember, newSession, cookieHeader, redirect, safeNext} from '../../paywall/gate.mjs';

export async function onRequestGet({request, env}) {
  const u = new URL(request.url);
  const id = u.searchParams.get('session_id') || '';
  const next = safeNext(u.searchParams.get('next'));
  if (!/^cs_[A-Za-z0-9_]+$/.test(id)) return redirect('/join');
  try {
    const s = await stripe(env, 'GET', `/checkout/sessions/${id}?expand[]=subscription`);
    const email = (s.customer_details && s.customer_details.email) || s.customer_email;
    const status = s.subscription && s.subscription.status;
    if (s.status !== 'complete' || !email || !status) return redirect('/join?error=checkout');
    await putMember(env, email, status, s.customer);
    return redirect(next === '/' ? '/?welcome=1' : next, {'Set-Cookie': cookieHeader(await newSession(env, email, status))});
  } catch (e) {
    console.log(String(e));
    return redirect('/join?error=checkout');
  }
}
