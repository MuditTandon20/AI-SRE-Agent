import { readFileSync } from "node:fs";
import { scryptSync, timingSafeEqual } from "node:crypto";
import { z } from "zod";

const accountSchema = z.object({
  name: z.string().regex(/^[a-zA-Z0-9_.-]{1,64}$/),
  password_hash: z.string().regex(/^scrypt\$[a-f0-9]{32}\$[a-f0-9]{128}$/),
  api_token: z.string().min(32),
});
export function consoleAccounts() {
  if (!process.env.CONSOLE_USERS_FILE) return null;
  const accounts = z
    .array(accountSchema)
    .parse(JSON.parse(readFileSync(process.env.CONSOLE_USERS_FILE, "utf8")));
  if (new Set(accounts.map((a) => a.name)).size !== accounts.length)
    throw new Error("Duplicate console identities");
  return accounts;
}
export function verifyPassword(password: string, hash?: string) {
  // Equal-cost work for an unknown username.
  const [, salt, expected] = (
    hash || `scrypt$${"0".repeat(32)}$${"0".repeat(128)}`
  ).split("$");
  const actual = scryptSync(password, Buffer.from(salt, "hex"), 64);
  return timingSafeEqual(actual, Buffer.from(expected, "hex")) && !!hash;
}
