// Fixed one-minute windows held in this server's memory. Exact with one console process; on
// serverless hosting each instance counts separately, so there it only slows abuse down.
const windowMs = 60_000;
const maxClients = 10_000;
let windowStart = 0;
let total = 0;
const clients = new Map<string, number>();

export const perClient = 240;
export const overall = 3_000;

export function clientKey(headers: Headers) {
  // The reverse proxy overwrites this header, so its last entry is the real peer.
  return headers.get("x-forwarded-for")?.split(",").at(-1)?.trim() || "unknown";
}
export function admit(key: string, now = Date.now()) {
  if (now - windowStart >= windowMs || now < windowStart) {
    windowStart = now;
    total = 0;
    clients.clear();
  }
  const seen = clients.get(key) ?? 0;
  if (seen >= perClient || total >= overall) return false;
  if (!seen && clients.size >= maxClients) return false;
  clients.set(key, seen + 1);
  total += 1;
  return true;
}
export function secondsLeft(now = Date.now()) {
  return Math.max(1, Math.ceil((windowStart + windowMs - now) / 1000));
}
