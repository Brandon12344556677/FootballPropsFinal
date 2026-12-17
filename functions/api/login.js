// POST /api/login (the join page's "Email me a sign-in link"): a one-time link, good for 15 minutes,
// mailed through Resend (RESEND_API_KEY) from LOGIN_FROM. The answer is the same whether or not the
// email is a member, so the form never tells anyone who subscribes.
import {getMember, normEmail, validEmail, randomToken, redirect, safeNext, LOGIN_TTL_S} from '../../paywall/gate.mjs';

export async function onRequestPost({request, env}) {
  const origin = new URL(request.url).origin;
  const f = await request.formData().catch(() => new FormData());
  const email = normEmail(f.get('email'));
  const next = safeNext(f.get('next'));
  const done = redirect(`/join?sent=1&next=${encodeURIComponent(next)}`);
  if (!validEmail(email)) return redirect(`/join?error=email&next=${encodeURIComponent(next)}`);
  // one link a minute per address
  if (await env.SUBS.get('rl:' + email)) return done;
  await env.SUBS.put('rl:' + email, '1', {expirationTtl: 60});
  const m = await getMember(env, email);
  if (!m) return done;
  const tok = randomToken();
  await env.SUBS.put('t:' + tok, JSON.stringify({e: email, n: next}), {expirationTtl: LOGIN_TTL_S});
  const link = `${origin}/api/verify?t=${tok}`;
  const r = await fetch('https://api.resend.com/emails', {
    method: 'POST',
    headers: {Authorization: `Bearer ${env.RESEND_API_KEY}`, 'Content-Type': 'application/json'},
    body: JSON.stringify({
      from: env.LOGIN_FROM || 'Prop Streak Lab <login@propstreaklab.com>',
      to: [email],
      subject: 'Your Prop Streak Lab sign-in link',
      text: `Tap to sign in to Prop Streak Lab:\n\n${link}\n\nThe link works once, for 15 minutes. ` +
            `If you didn't ask for it, ignore this email.\n\nProp Streak Lab LLC`,
      html: `<p>Tap to sign in to Prop Streak Lab:</p><p><a href="${link}">Sign in</a></p>` +
            `<p>The link works once, for 15 minutes. If you didn't ask for it, ignore this email.</p><p>Prop Streak Lab LLC</p>`,
    }),
  });
  if (!r.ok) console.log('resend', r.status, await r.text());
  return done;
}
