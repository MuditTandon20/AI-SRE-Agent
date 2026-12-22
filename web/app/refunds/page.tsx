import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { LegalPage } from "@/components/legal";
import { currentOffer } from "@/lib/offer";
import { hostedWorkspaces } from "@/lib/public-demo";

export const metadata: Metadata = {
  title: "Cancellation and refunds · AI SRE Agent",
};
export default async function Refunds() {
  if (!hostedWorkspaces() || !(await currentOffer()).paid_plans) notFound();
  return (
    <LegalPage title="Cancellation and refunds" updated="22 December 2026">
      <h2>Cancel at any time</h2>
      <p>
        Cancel from your account page. There are no further charges, and your
        plan keeps working until the end of the month you paid for.
      </p>
      <h2>Refunds</h2>
      <p>
        If the paid plan is not right for you, ask within 7 days of your first
        payment for a full refund. If you were charged by mistake or twice, ask
        at any time. Refunds go back to the original payment method through
        Razorpay; your bank decides how long it takes to appear.
      </p>
      <h2>Deleting your workspace</h2>
      <p>
        Deletion cancels the plan immediately and ends access. It does not
        refund the current month by itself, so ask first if you want a refund.
      </p>
    </LegalPage>
  );
}
