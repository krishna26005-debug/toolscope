import { NextRequest, NextResponse } from "next/server";
import { SESSION_COOKIE, authEnabled, verifySessionToken } from "@/lib/auth";

/** Optimistic page gate: with login enabled, send visitors without a valid session cookie to /login.
 *  The /api proxy route re-checks the cookie itself, so this is not the only line of defence. */
export async function proxy(req: NextRequest) {
  if (!authEnabled()) return NextResponse.next();
  if (await verifySessionToken(req.cookies.get(SESSION_COOKIE)?.value)) return NextResponse.next();
  return NextResponse.redirect(new URL("/login", req.url));
}

export const config = { matcher: ["/((?!api|login|_next/static|_next/image|.*\\.(?:png|svg|ico|jpg|jpeg|webp|woff2?)$).*)"] };
