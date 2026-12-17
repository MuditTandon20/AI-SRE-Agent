import { cookies } from "next/headers";
import { consoleAccounts, verifyPassword } from "@/lib/accounts";
import {
  cookieName,
  equal,
  makeSession,
  sameOrigin,
  sessionSeconds,
} from "@/lib/auth";
import { publicDemo } from "@/lib/public-demo";

const attempts = new Map<string, { count: number; until: number }>();
export async function POST(request: Request) {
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
