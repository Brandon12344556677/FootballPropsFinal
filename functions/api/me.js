// GET /api/me: whether this browser is signed in as a member (app.js shows Join or Account from it).
// POST /api/me with action=logout signs out.
import {readSession, getCookie, cookieHeader, LIVE, json, redirect} from '../../paywall/gate.mjs';

export async function onRequestGet({request, env}) {
  if (env.PAYWALL !== 'on') return json({paywall: false, member: true});
  const s = await readSession(env.SESSION_SECRET, getCookie(request));
  return json({paywall: true, member: !!(s && LIVE.has(s.s)), signedIn: !!s, status: s ? s.s : null});
}

export async function onRequestPost({request}) {
  const f = await request.formData().catch(() => new FormData());
  if (f.get('action') !== 'logout') return json({error: 'unknown action'}, 400);
  return redirect('/?signedout=1', {'Set-Cookie': cookieHeader('', 0)});
}
