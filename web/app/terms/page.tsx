import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { LegalPage } from "@/components/legal";
import { currentOffer } from "@/lib/offer";
import { hostedWorkspaces } from "@/lib/public-demo";

export const metadata: Metadata = { title: "Terms · AI SRE Agent" };
export default async function Terms() {
  if (!hostedWorkspaces()) notFound();
  const { paid_plans } = await currentOffer();
  return (
    <LegalPage title="Terms of use" updated="22 December 2026">
      <h2>The service</h2>
      <p>
        AI SRE Agent reads the alerts and evidence you send and writes a report
        of possible causes. Reports can be wrong or incomplete. Check them
        before you act; you decide what to change on your systems.
      </p>
      <h2>Your account</h2>
      <p>
        Keep your password and ingest key private. You are responsible for what
        is sent with them. Replace the ingest key at once if it leaks.
      </p>
      <h2>What you may send</h2>
      <p>
        Send only data you are allowed to share. Do not send passwords, keys,
        payment card data, health records or other sensitive personal data.
        Masking catches common secrets, not all of them.
      </p>
      <h2>Fair use</h2>
      <p>
        Each workspace has limits, shown on its account page. Do not try to get
        around them, reach another workspace, or disrupt the service.
      </p>
      <h2>Payment</h2>
      {paid_plans ? (
        <p>
          Paid plans are billed monthly in advance through Razorpay until you
          cancel. See <Link href="/refunds">cancellation and refunds</Link>.
        </p>
      ) : (
        <p>The service is free. Nothing is on sale and no payment is taken.</p>
      )}
      <h2>Availability</h2>
      <p>
        The service is provided as it is, without a promise of uptime. Do not
        make it your only alerting or monitoring.
      </p>
      <h2>Ending your use</h2>
      <p>
        You can delete your workspace at any time from your account page. An
        account that breaks these terms may be closed.
      </p>
    </LegalPage>
  );
}
