import { backend } from "./backend";
import { readStrings } from "./json-request";
import { setMemberSession } from "./member-session";
import { hostedWorkspaces } from "./public-demo";

const refusals: Record<number, string> = {
  403: "Accounts are by invite only right now.",
  409: "That username is taken; choose another.",
  410: "This invite link was used already or has expired. Ask for a new one.",
  422: "Username: 3-32 lowercase letters, digits, . _ or -. Password: at least 10 characters.",
  429: "Today's sign-ups are full. Try again tomorrow.",
};
export async function createAccount(
  request: Request,
  path: "/auth/invite" | "/auth/signup",
  fields: string[],
) {
  if (!hostedWorkspaces())
    return Response.json({ detail: "Not found" }, { status: 404 });
  const body = await readStrings(request, fields);
  if (body instanceof Response) return body;
  try {
    const reply = await backend(path, body);
    if (!reply.ok)
      return Response.json(
        {
          detail: refusals[reply.status] || "Sign-up is unavailable right now",
        },
        { status: refusals[reply.status] ? reply.status : 503 },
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
