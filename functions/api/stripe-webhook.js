// POST /api/stripe-webhook: Stripe tells the site when a membership starts, renews, lapses or is cancelled.
// In Stripe: Developers -> Webhooks -> endpoint https://propstreaklab.com/api/stripe-webhook with the events
// customer.subscription.created, customer.subscription.updated, customer.subscription.deleted;
// its signing secret goes in the STRIPE_WEBHOOK_SECRET secret.
import {stripe, stripeSignatureOk, putMember, json} from '../../paywall/gate.mjs';

export async function onRequestPost({request, env}) {
  const body = await request.text();
  if (!(await stripeSignatureOk(env.STRIPE_WEBHOOK_SECRET, request.headers.get('Stripe-Signature'), body)))
    return json({error: 'bad signature'}, 400);
  const ev = JSON.parse(body);
  if (!/^customer\.subscription\.(created|updated|deleted)$/.test(ev.type)) return json({ok: true, ignored: ev.type});
  const sub = ev.data.object;
  const status = ev.type.endsWith('deleted') ? 'canceled' : sub.status;
  try {
    const cust = await stripe(env, 'GET', `/customers/${sub.customer}`);
    if (cust.email) await putMember(env, cust.email, status, sub.customer);
    return json({ok: true});
  } catch (e) {
    console.log(String(e));
    return json({error: 'retry'}, 500);   // Stripe retries a failed delivery
  }
}
