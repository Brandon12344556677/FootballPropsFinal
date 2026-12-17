// GET /api/portal (Account in the header): Stripe's billing page, where a member changes the card or cancels.
import {readSession, getCookie, getMember, stripe, redirect} from '../../paywall/gate.mjs';

export async function onRequestGet({request, env}) {
  const sess = await readSession(env.SESSION_SECRET, getCookie(request));
  if (!sess || sess.e === 'site-check') return redirect('/join');
  const m = await getMember(env, sess.e);
  if (!m || !m.c) return redirect('/join');
  try {
    const p = await stripe(env, 'POST', '/billing_portal/sessions', {customer: m.c, return_url: new URL(request.url).origin + '/'});
    return redirect(p.url);
  } catch (e) {
    console.log(String(e));
    return redirect('/join?error=portal');
  }
}
