import { NextResponse, type NextRequest } from "next/server";
import { publicDemo } from "@/lib/public-demo";
import { admit, clientKey, secondsLeft } from "@/lib/rate-limit";

// Next.js reads the nonce from this request header and puts it on its own scripts, so a
// script that reaches the page any other way does not run.
function contentSecurityPolicy(nonce: string) {
  const development =
    process.env.NODE_ENV === "development" ? " 'unsafe-eval'" : "";
  return [
    "default-src 'self'",
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${development}`,
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data:",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ].join("; ");
}
export function proxy(request: NextRequest) {
  if (publicDemo() && !admit(clientKey(request.headers)))
    return Response.json(
      { detail: "Too many requests. Wait a moment and try again." },
      { status: 429, headers: { "Retry-After": String(secondsLeft()) } },
    );
  if (request.nextUrl.pathname.startsWith("/api/")) return NextResponse.next();
  const policy = contentSecurityPolicy(
    Buffer.from(crypto.getRandomValues(new Uint8Array(16))).toString("base64"),
  );
  const headers = new Headers(request.headers);
  headers.set("Content-Security-Policy", policy);
  const response = NextResponse.next({ request: { headers } });
  response.headers.set("Content-Security-Policy", policy);
  return response;
}
// Immutable build assets are cheap and cacheable; everything else is counted.
export const config = { matcher: ["/((?!_next/static).*)"] };
