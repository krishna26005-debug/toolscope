/**
 * Server-side proxy to the FastAPI backend.
 *
 * - The browser only ever talks to this origin. The backend URL and the optional API token are server-side env vars.
 * - Only an allowlist of read paths (GET) and three mutating paths (POST) is forwarded. Nothing else can be reached.
 * - The backend remains the security boundary (read-only public mode, token, rate limit, approval state machine).
 */
import { cookies } from "next/headers";
import { SESSION_COOKIE, authEnabled, verifySessionToken } from "@/lib/auth";

export const dynamic = "force-dynamic";

const BACKEND = (process.env.BACKEND_URL ?? "http://127.0.0.1:8000").replace(/\/$/, "");
const TOKEN = process.env.TOOLSCOPE_API_TOKEN ?? "";
const ID = "[A-Za-z0-9_-]{1,64}";

const GET_ALLOWED = [
  /^health$/, /^status$/, /^tools$/, /^scenarios$/, /^approvals$/, /^experiments$/, /^analysis\/failures$/, /^runs$/,
  new RegExp(`^runs/${ID}$`), new RegExp(`^runs/${ID}/(trace|approval)$`),
  /^experiments\/exp_[A-Za-z0-9]+$/, new RegExp(`^experiments/exp_[A-Za-z0-9]+/cases/${ID}/trace$`),
];
const POST_ALLOWED = [/^runs$/, new RegExp(`^runs/${ID}/(approve|reject)$`)];
const MAX_BODY = 8 * 1024;

function err(status: number, code: string, message: string) {
  return Response.json({ error: { code, message } }, { status });
}

async function forward(request: Request, { params }: { params: Promise<{ path: string[] }> }, method: "GET" | "POST") {
  const { path } = await params;
  const joined = path.join("/");
  const allowed = method === "GET" ? GET_ALLOWED : POST_ALLOWED;
  if (!allowed.some((re) => re.test(joined))) return err(404, "NOT_FOUND", "Unknown API path.");
  // With dashboard login on, every proxied call (except the bare health check platforms poll) needs a valid session cookie.
  if (authEnabled() && joined !== "health" && !(await verifySessionToken((await cookies()).get(SESSION_COOKIE)?.value))) {
    return err(401, "UNAUTHENTICATED", "Sign in to use the dashboard.");
  }

  const url = new URL(request.url);
  let body: string | undefined;
  if (method === "POST") {
    body = await request.text();
    if (body.length > MAX_BODY) return err(413, "BODY_TOO_LARGE", "Request body too large.");
  }
  const headers: Record<string, string> = { Accept: "application/json" };
  if (method === "POST") headers["Content-Type"] = "application/json";
  if (TOKEN) headers["X-API-Key"] = TOKEN;

  try {
    const upstream = await fetch(`${BACKEND}/${joined}${method === "GET" ? url.search : ""}`, {
      method, headers, body, redirect: "error", cache: "no-store",
      signal: AbortSignal.timeout(120_000), // live agent runs can take a while
    });
    const text = await upstream.text();
    return new Response(text, { status: upstream.status, headers: { "Content-Type": "application/json", "Cache-Control": "no-store" } });
  } catch {
    return err(502, "BACKEND_UNREACHABLE", "The ToolScope backend could not be reached. Is it running?");
  }
}

export async function GET(request: Request, ctx: { params: Promise<{ path: string[] }> }) {
  return forward(request, ctx, "GET");
}
export async function POST(request: Request, ctx: { params: Promise<{ path: string[] }> }) {
  return forward(request, ctx, "POST");
}
