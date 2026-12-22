import { cookies } from "next/headers";
import {
  cookieName,
  sameOrigin,
  sessionMember,
  sessionSubject,
} from "@/lib/auth";
import { consoleAccounts } from "@/lib/accounts";
import { backendUrl } from "@/lib/backend";
import { allowed, allowedMember, allowedPublic } from "@/lib/proxy-policy";
import { hostedWorkspaces, publicDemo } from "@/lib/public-demo";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";
// The API's own explanations for these are safe and useful to show a workspace member.
const memberDetails = new Set([409, 410, 413, 422, 429, 502]);
async function handle(
  request: Request,
  context: { params: Promise<{ path: string[] }> },
) {
  const demo = publicDemo();
  const session = (await cookies()).get(cookieName)?.value;
  const member = hostedWorkspaces() ? sessionMember(session) : null;
  const subject = member
    ? "member"
    : demo
      ? "public-demo"
      : sessionSubject(session);
  if (!subject)
    return Response.json({ detail: "Sign in to the console" }, { status: 401 });
  if (request.method !== "GET" && !sameOrigin(request))
    return Response.json({ detail: "Origin denied" }, { status: 403 });
  const path = (await context.params).path.join("/");
  const permitted = member ? allowedMember : demo ? allowedPublic : allowed;
  if (!permitted(request.method, path))
    return Response.json(
      { detail: "Operation unavailable in the console" },
      { status: 403 },
    );
  try {
    const target = backendUrl(`/${path}`);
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
    if (member) {
      // The API acts for this workspace only because the console's token comes with it.
      headers["X-Workspace-Id"] = String(member.workspace);
      headers["X-Member"] = member.username;
      headers["X-Member-Session"] = String(member.version);
    }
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
    if (!upstream.ok) {
      const own = member && memberDetails.has(upstream.status);
      const detail = own
        ? await upstream
            .json()
            .then((x) => (typeof x?.detail === "string" ? x.detail : null))
            .catch(() => null)
        : null;
      return Response.json(
        {
          detail:
            detail ||
            (upstream.status === 404
              ? "Record or report is not available yet."
              : upstream.status === 401
                ? member
                  ? "Your session ended. Sign in again."
                  : "Backend operator token is invalid. Check server configuration."
                : upstream.status === 409
                  ? "Action conflicts with current state or execution mode. Refresh and try again."
                  : upstream.status === 422
                    ? "Validation failed. Check configuration, permissions and diagnostic results."
                    : upstream.status === 403
                      ? "Your account does not have permission for this operation."
                      : "Backend request failed. Check API, database and migration status."),
        },
        { status: upstream.status },
      );
    }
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
