import { NextResponse, type NextRequest } from "next/server";
import { publicDemo } from "@/lib/public-demo";
import { admit, clientKey, secondsLeft } from "@/lib/rate-limit";

export function proxy(request: NextRequest) {
  if (!publicDemo()) return NextResponse.next();
  if (!admit(clientKey(request.headers)))
    return Response.json(
      { detail: "Too many requests. Wait a moment and try again." },
      { status: 429, headers: { "Retry-After": String(secondsLeft()) } },
    );
  return NextResponse.next();
}
// Immutable build assets are cheap and cacheable; everything else is counted.
export const config = { matcher: ["/((?!_next/static).*)"] };
