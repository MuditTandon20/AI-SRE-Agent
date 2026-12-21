import { cookies } from "next/headers";
import { consoleAccounts, verifyPassword } from "@/lib/accounts";
import {
  cookieName,
  equal,
  makeSession,
  sameOrigin,
  sessionSeconds,
} from "@/lib/auth";
import { backend } from "@/lib/backend";
import { setMemberSession } from "@/lib/member-session";
import { clientKey } from "@/lib/rate-limit";
import { hostedWorkspaces, publicDemo } from "@/lib/public-demo";

const attempts = new Map<string, { count: number; until: number }>();
async function memberLogin(request: Request) {
  if (!sameOrigin(request))
    return Response.json({ detail: "Origin denied" }, { status: 403 });
  const text = await request.text();
  if (text.length > 2048)
    return Response.json({ detail: "Request too large" }, { status: 413 });
  let body: { username?: unknown; password?: unknown };
  try {
    body = JSON.parse(text);
  } catch {
    return Response.json({ detail: "Invalid request" }, { status: 400 });
  }
  if (typeof body.username !== "string" || typeof body.password !== "string")
    return Response.json(
      { detail: "Enter username and password" },
      { status: 400 },
    );
  // Per-client bound here; the API also locks an account after repeated failures.
  const key = clientKey(request.headers);
  const attempt = attempts.get(key);
  if (attempt && attempt.until > Date.now() && attempt.count >= 20)
    return Response.json(
      { detail: "Too many sign-in attempts. Try again in one minute." },
      { status: 429 },
    );
  try {
    const reply = await backend("/auth/login", {
      username: body.username,
      password: body.password,
    });
    if (!reply.ok) {
      if (reply.status === 401) {
        if (attempts.size > 10_000) attempts.clear();
        attempts.set(key, {
          count: attempt && attempt.until > Date.now() ? attempt.count + 1 : 1,
          until:
            attempt && attempt.until > Date.now()
              ? attempt.until
              : Date.now() + 60_000,
        });
      }
      return Response.json(
        {
          detail:
            reply.status === 401
              ? "Wrong username or password"
              : reply.status === 429
                ? "Too many failed sign-ins; try again in 15 minutes"
                : "Sign-in is unavailable right now",
        },
        {
          status:
            reply.status === 401 || reply.status === 429 ? reply.status : 503,
        },
      );
    }
    await setMemberSession(await reply.json());
    return Response.json({ authenticated: true });
  } catch {
    return Response.json(
      { detail: "Sign-in is unavailable right now" },
      { status: 503 },
    );
  }
}
export async function POST(request: Request) {
  if (hostedWorkspaces()) return memberLogin(request);
  if (publicDemo())
    return Response.json({ detail: "No sign-in here" }, { status: 404 });
  if (!sameOrigin(request))
    return Response.json({ detail: "Origin denied" }, { status: 403 });
  if (
    (!process.env.CONSOLE_PASSWORD && !process.env.CONSOLE_USERS_FILE) ||
    !process.env.SESSION_SECRET ||
    process.env.SESSION_SECRET.length < 32
  )
    return Response.json(
      {
        detail:
          "Set CONSOLE_PASSWORD and SESSION_SECRET on the console server.",
      },
      { status: 503 },
    );
  // Process-wide bound; do not trust user-controlled forwarding headers as identity.
  const key = "console";
  const attempt = attempts.get(key);
  if (attempt && attempt.until > Date.now() && attempt.count >= 20)
    return Response.json(
      { detail: "Too many sign-in attempts. Try again in one minute." },
      { status: 429 },
    );
  const text = await request.text();
  if (text.length > 2048)
    return Response.json({ detail: "Request too large" }, { status: 413 });
  let password: unknown;
  let username: unknown;
  try {
    ({ password, username } = JSON.parse(text));
  } catch {
    return Response.json({ detail: "Invalid request" }, { status: 400 });
  }
  let subject = "legacy";
  let valid = false;
  try {
    const accounts = consoleAccounts();
    if (accounts) {
      const account = accounts.find((a) => a.name === username);
      valid =
        typeof password === "string" &&
        verifyPassword(password, account?.password_hash);
      if (account) subject = account.name;
    } else {
      valid =
        typeof password === "string" &&
        equal(password, process.env.CONSOLE_PASSWORD!);
    }
  } catch {
    return Response.json(
      { detail: "Console accounts configuration is invalid" },
      { status: 503 },
    );
  }
  if (!valid) {
    attempts.set(key, {
      count: attempt && attempt.until > Date.now() ? attempt.count + 1 : 1,
      until:
        attempt && attempt.until > Date.now()
          ? attempt.until
          : Date.now() + 60_000,
    });
    return Response.json(
      { detail: "Invalid sign-in credentials" },
      { status: 401 },
    );
  }
  attempts.delete(key);
  (await cookies()).set(cookieName, makeSession(Date.now(), subject), {
    httpOnly: true,
    sameSite: "strict",
    secure: process.env.COOKIE_SECURE === "true",
    path: "/",
    maxAge: sessionSeconds,
  });
  return Response.json({ authenticated: true });
}
export async function DELETE(request: Request) {
  if (!sameOrigin(request))
    return Response.json({ detail: "Origin denied" }, { status: 403 });
  (await cookies()).delete(cookieName);
  return Response.json({ authenticated: false });
}
