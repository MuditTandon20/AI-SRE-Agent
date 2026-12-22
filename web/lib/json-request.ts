import { sameOrigin } from "./auth";

// Small JSON bodies for the console's own routes. Returns the named strings or a refusal.
export async function readStrings<K extends string>(
  request: Request,
  names: readonly K[],
): Promise<Record<K, string> | Response> {
  if (!sameOrigin(request))
    return Response.json({ detail: "Origin denied" }, { status: 403 });
  const text = await request.text();
  if (text.length > 2048)
    return Response.json({ detail: "Request too large" }, { status: 413 });
  let body: Record<string, unknown>;
  try {
    body = Object(JSON.parse(text));
  } catch {
    return Response.json({ detail: "Invalid request" }, { status: 400 });
  }
  if (!names.every((name) => typeof body[name] === "string"))
    return Response.json({ detail: "Fill in every field" }, { status: 400 });
  return Object.fromEntries(names.map((name) => [name, body[name]])) as Record<
    K,
    string
  >;
}
