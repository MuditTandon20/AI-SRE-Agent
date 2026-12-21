// Server-side calls from the console to the API, with the console's own token.
export function backendUrl(path: string) {
  return new URL(path, process.env.API_BASE_URL || "http://127.0.0.1:8010");
}
export async function backend(
  path: string,
  body: unknown,
  headers: Record<string, string> = {},
) {
  return fetch(backendUrl(path), {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${process.env.API_TOKEN}`,
      ...headers,
    },
    body: JSON.stringify(body),
    cache: "no-store",
    signal: AbortSignal.timeout(30_000),
    redirect: "error",
  });
}
