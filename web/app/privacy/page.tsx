import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { LegalPage } from "@/components/legal";
import { plans } from "@/lib/plans";
import { hostedWorkspaces } from "@/lib/public-demo";

export const metadata: Metadata = { title: "Privacy · AI SRE Agent" };
export default function Privacy() {
  if (!hostedWorkspaces()) notFound();
  return (
    <LegalPage title="Privacy" updated="22 December 2026">
      <h2>What is stored</h2>
      <ul>
        <li>Your username, workspace name and a hash of your password.</li>
        <li>
          The alerts and evidence you send, with common secrets masked, and the
          reports made from them.
        </li>
        <li>Your Groq key, if you add one, in encrypted form.</li>
        <li>
          For a paid plan: the Razorpay subscription number, its state and the
          date it is paid until. Card and UPI details go only to Razorpay.
        </li>
      </ul>
      <h2>Who else processes it</h2>
      <ul>
        <li>Vercel runs the site and the API.</li>
        <li>Neon hosts the database.</li>
        <li>
          Groq receives alert text and evidence, but only if you add your own
          key.
        </li>
        <li>Razorpay handles payments, if you buy a plan.</li>
      </ul>
      <h2>How long it is kept</h2>
      <p>
        Incidents are removed when new alerts arrive after your plan&apos;s
        retention period: {plans.free.limits.retention_days} days on Free,{" "}
        {plans.pro.limits.retention_days} on Pro and{" "}
        {plans.team.limits.retention_days} on Team. Deleting your workspace
        removes your account, alerts, reports and keys from the live database at
        once. The database host&apos;s recovery history keeps older copies for a
        limited time.
      </p>
      <h2>Cookies</h2>
      <p>
        One cookie keeps you signed in and one remembers your colour theme.
        There is no advertising or tracking.
      </p>
      <h2>Your choices</h2>
      <p>
        You can export any report as Markdown or JSON, and delete your workspace
        from your account page.
      </p>
    </LegalPage>
  );
}
