// POST /api/checkout (the join page's button): a Stripe Checkout page for the membership,
// 7 days free then $9.99 a month (the price is STRIPE_PRICE_ID; the trial length is TRIAL_DAYS here).
import {stripe, redirect, safeNext, normEmail, validEmail} from '../../paywall/gate.mjs';

export const TRIAL_DAYS = 7;

export async function onRequestPost({request, env}) {
  const origin = new URL(request.url).origin;
  const f = await request.formData().catch(() => new FormData());
  const next = safeNext(f.get('next'));
  const email = normEmail(f.get('email'));
  try {
    const s = await stripe(env, 'POST', '/checkout/sessions', {
      mode: 'subscription',
      line_items: {0: {price: env.STRIPE_PRICE_ID, quantity: 1}},
      subscription_data: {trial_period_days: TRIAL_DAYS},
      payment_method_collection: 'always',
      allow_promotion_codes: 'true',
      customer_email: validEmail(email) ? email : undefined,
      success_url: `${origin}/api/welcome?session_id={CHECKOUT_SESSION_ID}&next=${encodeURIComponent(next)}`,
      cancel_url: `${origin}/join?next=${encodeURIComponent(next)}`,
    });
    return redirect(s.url);
  } catch (e) {
    console.log(String(e));
    return redirect('/join?error=checkout');
  }
}
