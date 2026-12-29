import { cookies } from "next/headers";
import { SESSION_COOKIE, authEnabled, verifySessionToken } from "@/lib/auth";

export const dynamic = "force-dynamic";

export async function GET() {
  const required = authEnabled();
  const authenticated = required ? await verifySessionToken((await cookies()).get(SESSION_COOKIE)?.value) : true;
  return Response.json({ authRequired: required, authenticated }, { headers: { "Cache-Control": "no-store" } });
}
