import { cookies } from "next/headers";
import { cookieName, sameOrigin, sessionSubject } from "@/lib/auth";
import { consoleAccounts } from "@/lib/accounts";
import { allowed, allowedPublic } from "@/lib/proxy-policy";
import { publicDemo } from "@/lib/public-demo";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";
async function handle(
  request: Request,
  context: { params: Promise<{ path: string[] }> },
) {
  const demo = publicDemo();
  const subject = demo
    ? "public-demo"
    : sessionSubject((await cookies()).get(cookieName)?.value);
  if (!subject)
    return Response.json({ detail: "Sign in to the console" }, { status: 401 });
  if (request.method !== "GET" && !sameOrigin(request))
    return Response.json({ detail: "Origin denied" }, { status: 403 });
  const path = (await context.params).path.join("/");
  if (!(demo ? allowedPublic : allowed)(request.method, path))
    return Response.json(
      { detail: "Operation unavailable in the console" },
      { status: 403 },
    );
  try {
    const base = process.env.API_BASE_URL || "http://127.0.0.1:8010";
    const target = new URL(`/${path}`, base);
    target.search = new URL(request.url).search;
    const headers: Record<string, string> = {
      "Content-Type": "application/json",
    };
    const accounts = demo ? null : consoleAccounts();
    const token = accounts
      ? accounts.find((a) => a.name === subject)?.api_token
      : demo || subject === "legacy"
        ? process.env.API_TOKEN
        : undefined;
    if (accounts && !token)
      return Response.json(
        { detail: "Account no longer available" },
        { status: 401 },
      );
    if (token) headers.Authorization = `Bearer ${token}`;
    const body = request.method === "GET" ? undefined : await request.text();
    if (body && Buffer.byteLength(body) > 262144)
      return Response.json({ detail: "Request too large" }, { status: 413 });
    const upstream = await fetch(target, {
      method: request.method,
      headers,
      body,
      cache: "no-store",
      signal: AbortSignal.timeout(75_000),
      redirect: "error",
    });
    if (!upstream.ok)
      return Response.json(
        {
          detail:
            upstream.status === 404
              ? "Record or report is not available yet."
              : upstream.status === 401
                ? "Backend operator token is invalid. Check server configuration."
                : upstream.status === 409
                  ? "Action conflicts with current state or execution mode. Refresh and try again."
                  : upstream.status === 422
                    ? "Validation failed. Check configuration, permissions and diagnostic results."
                    : upstream.status === 403
                      ? "Your account does not have permission for this operation."
                      : "Backend request failed. Check API, database and migration status.",
        },
        { status: upstream.status },
      );
    return new Response(await upstream.text(), {
      status: upstream.status,
      headers: {
        "Content-Type":
          upstream.headers.get("content-type") || "application/json",
        "Cache-Control": "no-store",
      },
    });
  } catch {
    return Response.json(
      {
        detail:
          "API unavailable or request timed out. Check API_BASE_URL and stack health.",
      },
      { status: 503 },
    );
  }
}
export {
  handle as GET,
  handle as POST,
  handle as PUT,
  handle as PATCH,
  handle as DELETE,
};
