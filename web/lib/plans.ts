// A copy of ai_sre_agent/plans.json, which the API charges and enforces; a test compares them.
import catalog from "./plans.json";

export type PlanName = keyof typeof catalog.plans;
export const plans = catalog.plans;
export const planNames = Object.keys(plans) as PlanName[];
export const rupees = (amount: number) =>
  "₹" + amount.toLocaleString("en-IN", { maximumFractionDigits: 2 });

// Only Razorpay's own pages may receive a member who is about to pay.
export function checkoutAddress(value: unknown) {
  try {
    const url = new URL(String(value));
    return url.protocol === "https:" &&
      !url.username &&
      (url.hostname === "rzp.io" || url.hostname.endsWith(".razorpay.com"))
      ? url.href
      : null;
  } catch {
    return null;
  }
}
