// GET /api/verify?t=...: the link from the sign-in email. Works once; signs the member in.
import {getMember, newSession, cookieHeader, redirect, safeNext} from '../../paywall/gate.mjs';

export async function onRequestGet({request, env}) {
  const t = new URL(request.url).searchParams.get('t') || '';
  if (!/^[0-9a-f]{48}$/.test(t)) return redirect('/join?error=link');
  const v = await env.SUBS.get('t:' + t);
  if (!v) return redirect('/join?error=link');
  await env.SUBS.delete('t:' + t);
  const {e, n} = JSON.parse(v);
  const m = await getMember(env, e);
  if (!m) return redirect('/join?error=link');
  return redirect(safeNext(n), {'Set-Cookie': cookieHeader(await newSession(env, e, m.s))});
}
