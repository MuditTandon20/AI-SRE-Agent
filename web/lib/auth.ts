import { createHmac, timingSafeEqual } from "node:crypto";

export const cookieName = "sre_session";
export const sessionSeconds = 8 * 60 * 60;

function secret() {
  const value = process.env.SESSION_SECRET;
  if (!value || value.length < 32)
    throw new Error("Console session secret is not configured");
  return value;
}
export function equal(a: string, b: string) {
  // Hash first to compare constant-length buffers.
  const key = secret();
  return timingSafeEqual(
    createHmac("sha256", key).update(a).digest(),
    createHmac("sha256", key).update(b).digest(),
  );
}
export function makeSession(now = Date.now(), subject = "legacy") {
  const expires = String(Math.floor(now / 1000) + sessionSeconds);
  const payload = `${expires}.${Buffer.from(subject).toString("base64url")}`;
  return `${payload}.${createHmac("sha256", secret()).update(payload).digest("hex")}`;
}
export function validSession(value?: string, now = Date.now()) {
  if (!value) return false;
  if (!/^\d+\.[A-Za-z0-9_-]{1,100}\.[a-f0-9]{64}$/.test(value)) return false;
  const [expires, subject, signature] = value.split(".");
  if (
    !expires ||
    !signature ||
    !/^\d+$/.test(expires) ||
    Number(expires) <= now / 1000 ||
    Number(expires) > now / 1000 + sessionSeconds + 5
  )
    return false;
  try {
    return equal(
      signature,
      createHmac("sha256", secret())
        .update(`${expires}.${subject}`)
        .digest("hex"),
    );
  } catch {
    return false;
  }
}
export function sessionSubject(value?: string) {
  if (!validSession(value)) return null;
  return Buffer.from(value!.split(".")[1], "base64url").toString("utf8");
}
export function sameOrigin(request: Request) {
  const url = new URL(request.url);
  const expected =
    process.env.CONSOLE_ORIGIN ||
    `${url.protocol}//${request.headers.get("host") || url.host}`;
  return (
    request.headers.get("origin") === expected &&
    request.headers.get("sec-fetch-site") !== "cross-site"
  );
}
export type Member = { workspace: number; username: string; version: number };
// Members' sessions carry "m:<workspace>:<username>:<session version>" as their subject. The
// API refuses an older version, so changing a password signs every other browser out.
export function memberSubject(member: Member) {
  return `m:${member.workspace}:${member.username}:${member.version}`;
}
export function sessionMember(value?: string): Member | null {
  const match =
    /^m:([1-9]\d{0,17}):([a-z0-9][a-z0-9_.-]{2,31})(?::([1-9]\d{0,8}))?$/.exec(
      sessionSubject(value) || "",
    );
  return match
    ? {
        workspace: Number(match[1]),
        username: match[2],
        version: Number(match[3] || 1),
      }
    : null;
}
