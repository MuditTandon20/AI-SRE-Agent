import { sameOrigin } from "@/lib/auth";
import { backend } from "@/lib/backend";
import { hostedWorkspaces } from "@/lib/public-demo";
import { setMemberSession } from "@/lib/member-session";

// Accepts an invite: creates the member's workspace and signs them in.
export async function POST(request: Request) {
  if (!hostedWorkspaces())
    return Response.json({ detail: "Not found" }, { status: 404 });
  if (!sameOrigin(request))
    return Response.json({ detail: "Origin denied" }, { status: 403 });
  const text = await request.text();
  if (text.length > 2048)
    return Response.json({ detail: "Request too large" }, { status: 413 });
  let body: Record<string, unknown>;
  try {
    body = JSON.parse(text);
  } catch {
    return Response.json({ detail: "Invalid request" }, { status: 400 });
  }
  const fields = ["token", "username", "password", "workspace_name"];
  if (!fields.every((name) => typeof body[name] === "string"))
    return Response.json({ detail: "Fill in every field" }, { status: 400 });
  try {
    const reply = await backend(
      "/auth/invite",
      Object.fromEntries(fields.map((name) => [name, body[name]])),
    );
    if (!reply.ok)
      return Response.json(
        {
          detail:
            reply.status === 409
              ? "That username is taken; choose another."
              : reply.status === 410
                ? "This invite link was used already or has expired. Ask for a new one."
                : reply.status === 422
                  ? "Username: 3-32 lowercase letters, digits, . _ or -. Password: at least 10 characters."
                  : "Sign-up is unavailable right now",
        },
        { status: [409, 410, 422].includes(reply.status) ? reply.status : 503 },
      );
    await setMemberSession(await reply.json());
    return Response.json({ authenticated: true }, { status: 201 });
  } catch {
    return Response.json(
      { detail: "Sign-up is unavailable right now" },
      { status: 503 },
    );
  }
}
