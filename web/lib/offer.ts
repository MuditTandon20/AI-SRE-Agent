import { backendUrl } from "./backend";
import { hostedWorkspaces } from "./public-demo";

export type Offer = { open_signup: boolean; paid_plans: boolean };
const closed: Offer = { open_signup: false, paid_plans: false };

// Asks the API what it accepts right now; if it cannot say, the site offers nothing.
export async function currentOffer(): Promise<Offer> {
  if (!hostedWorkspaces()) return closed;
  try {
    const reply = await fetch(backendUrl("/plans"), {
      headers: { Authorization: `Bearer ${process.env.API_TOKEN}` },
      cache: "no-store",
      signal: AbortSignal.timeout(8_000),
      redirect: "error",
    });
    return reply.ok ? { ...closed, ...(await reply.json()) } : closed;
  } catch {
    return closed;
  }
}
