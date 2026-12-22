import { cookies } from "next/headers";
import { cookieName, sessionMember, type Member } from "@/lib/auth";
import { backend } from "@/lib/backend";
import { readStrings } from "@/lib/json-request";
import { setMemberSession } from "@/lib/member-session";
import { hostedWorkspaces } from "@/lib/public-demo";

async function signedInMember() {
  return hostedWorkspaces()
    ? sessionMember((await cookies()).get(cookieName)?.value)
    : null;
}
function asMember(member: Member) {
  return {
    "X-Workspace-Id": String(member.workspace),
    "X-Member": member.username,
    "X-Member-Session": String(member.version),
  };
}
async function refused(reply: Response) {
  const known = [422, 502].includes(reply.status);
  const detail = known
    ? await reply
        .json()
        .then((x) => (typeof x?.detail === "string" ? x.detail : null))
        .catch(() => null)
    : null;
  return Response.json(
    {
      detail:
        detail ||
        (reply.status === 401
          ? "Your session ended. Sign in again."
          : reply.status === 422
            ? "Use at least 10 characters for the new password."
            : "The change was not made. Try again."),
    },
    { status: known || reply.status === 401 ? reply.status : 503 },
  );
}
const signIn = () =>
  Response.json({ detail: "Sign in to the console" }, { status: 401 });
const unavailable = () =>
  Response.json(
    { detail: "The change was not confirmed. Try again." },
    { status: 503 },
  );

// Changes the password. Other browsers are signed out; this one gets the new session.
export async function PUT(request: Request) {
  const member = await signedInMember();
  if (!member) return signIn();
  const body = await readStrings(request, ["current", "new"]);
  if (body instanceof Response) return body;
  try {
    const reply = await backend("/workspace/password", body, asMember(member));
    if (!reply.ok) return refused(reply);
    await setMemberSession(await reply.json());
    return Response.json({ changed: true });
  } catch {
    return unavailable();
  }
}
// Deletes the workspace, everything in it and the account.
export async function DELETE(request: Request) {
  const member = await signedInMember();
  if (!member) return signIn();
  const body = await readStrings(request, ["password"]);
  if (body instanceof Response) return body;
  try {
    const reply = await backend("/workspace/delete", body, asMember(member));
    if (!reply.ok) return refused(reply);
    (await cookies()).delete(cookieName);
    return Response.json({ deleted: true });
  } catch {
    return unavailable();
  }
}
