/**
 * Dashboard login (optional). Server-side only: the password and the signing secret are never sent to the browser.
 *
 * - Off unless DASHBOARD_PASSWORD is set (the read-only public demo leaves it unset: it has nothing to protect).
 * - When on, DASHBOARD_SESSION_SECRET (>= 32 chars) is required. A missing/short secret fails CLOSED: nobody can log in.
 * - The session is a signed, expiring, httpOnly cookie: "<expiryMs>.<hmac-sha256(secret, expiryMs)>". No server-side store.
 * - This gates who can use the dashboard. The backend still enforces its own token, roles and the approval state machine.
 */
export const SESSION_COOKIE = "toolscope_session";
export const SESSION_TTL_S = 12 * 60 * 60;

const enc = new TextEncoder();

export function authEnabled(env: Record<string, string | undefined> = process.env): boolean {
  return !!env.DASHBOARD_PASSWORD;
}

function secretOf(env: Record<string, string | undefined>): string | null {
  const s = env.DASHBOARD_SESSION_SECRET ?? "";
  return s.length >= 32 ? s : null;
}

export function authMisconfigured(env: Record<string, string | undefined> = process.env): boolean {
  return authEnabled(env) && secretOf(env) === null;
}

async function hmac(secret: string, message: string): Promise<Uint8Array> {
  const key = await crypto.subtle.importKey("raw", enc.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  return new Uint8Array(await crypto.subtle.sign("HMAC", key, enc.encode(message)));
}

function hex(b: Uint8Array): string {
  return Array.from(b, (x) => x.toString(16).padStart(2, "0")).join("");
}

function equalBytes(a: Uint8Array, b: Uint8Array): boolean {
  if (a.length !== b.length) return false;
  let d = 0;
  for (let i = 0; i < a.length; i++) d |= a[i] ^ b[i];
  return d === 0;
}

export async function createSessionToken(env: Record<string, string | undefined> = process.env, now = Date.now()): Promise<string | null> {
  const secret = secretOf(env);
  if (!secret) return null;
  const exp = String(now + SESSION_TTL_S * 1000);
  return `${exp}.${hex(await hmac(secret, exp))}`;
}

export async function verifySessionToken(token: string | undefined, env: Record<string, string | undefined> = process.env, now = Date.now()): Promise<boolean> {
  const secret = secretOf(env);
  if (!secret || !token) return false;
  const [exp, sig, ...rest] = token.split(".");
  if (!exp || !sig || rest.length || !/^\d{10,16}$/.test(exp) || !/^[0-9a-f]{64}$/.test(sig)) return false;
  if (Number(exp) <= now) return false;
  return equalBytes(enc.encode(hex(await hmac(secret, exp))), enc.encode(sig));
}

/** Constant-time password check: both sides are HMAC'd first so the comparison length never depends on the input. */
export async function passwordMatches(input: string, env: Record<string, string | undefined> = process.env): Promise<boolean> {
  const secret = secretOf(env);
  const expected = env.DASHBOARD_PASSWORD;
  if (!secret || !expected) return false;
  return equalBytes(await hmac(secret, input), await hmac(secret, expected));
}

/** Failed-login throttle (per client key, in memory): at most `max` failures per window. */
export function makeThrottle(max = 5, windowMs = 60_000) {
  const fails = new Map<string, number[]>();
  return {
    blocked(key: string, now = Date.now()): boolean {
      const recent = (fails.get(key) ?? []).filter((t) => now - t < windowMs);
      fails.set(key, recent);
      return recent.length >= max;
    },
    fail(key: string, now = Date.now()) {
      fails.set(key, [...(fails.get(key) ?? []).filter((t) => now - t < windowMs), now]);
    },
    clear(key: string) {
      fails.delete(key);
    },
  };
}
