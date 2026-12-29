import { SESSION_COOKIE, SESSION_TTL_S, authEnabled, authMisconfigured, createSessionToken, makeThrottle, passwordMatches } from "@/lib/auth";

export const dynamic = "force-dynamic";
const throttle = makeThrottle(5, 60_000);

function json(status: number, body: unknown, headers: Record<string, string> = {}) {
  return Response.json(body, { status, headers: { "Cache-Control": "no-store", ...headers } });
}

export async function POST(request: Request) {
  if (!authEnabled()) return json(404, { error: { code: "AUTH_DISABLED", message: "Login is not enabled on this deployment." } });
  if (authMisconfigured()) return json(500, { error: { code: "AUTH_MISCONFIGURED", message: "Login is enabled but DASHBOARD_SESSION_SECRET (32+ characters) is not set." } });
  const client = (request.headers.get("x-forwarded-for") ?? "unknown").split(",")[0].trim();
  if (throttle.blocked(client)) return json(429, { error: { code: "RATE_LIMITED", message: "Too many failed attempts. Wait a minute." } });
  let password = "";
  try {
    const text = await request.text();
    if (text.length > 1024) return json(413, { error: { code: "BODY_TOO_LARGE", message: "Request body too large." } });
    password = String(JSON.parse(text)?.password ?? "");
  } catch {
    return json(400, { error: { code: "BAD_REQUEST", message: "Expected JSON with a password." } });
  }
  if (!(await passwordMatches(password))) {
    throttle.fail(client);
    return json(401, { error: { code: "BAD_CREDENTIALS", message: "Wrong password." } });
  }
  throttle.clear(client);
  const token = (await createSessionToken())!;
  const secure = new URL(request.url).protocol === "https:" || request.headers.get("x-forwarded-proto") === "https";
  const cookie = `${SESSION_COOKIE}=${token}; Path=/; HttpOnly; SameSite=Strict; Max-Age=${SESSION_TTL_S}${secure ? "; Secure" : ""}`;
  return json(200, { ok: true }, { "Set-Cookie": cookie });
}
