import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { PlanCards } from "@/components/plan-cards";
import { Site } from "@/components/site";
import { currentOffer } from "@/lib/offer";
import { plans, rupees } from "@/lib/plans";
import { hostedWorkspaces } from "@/lib/public-demo";

export const metadata: Metadata = { title: "Pricing · AI SRE Agent" };
const questions = [
  [
    "What does the model cost?",
    "You add your own Groq key and Groq bills you under its own terms. Without a key, a rules baseline answers. It costs nothing but recognises only known error signatures.",
  ],
  [
    "What counts as an investigation?",
    "One run of the agent on one incident. Repeated alerts for an open incident join it and do not start another run.",
  ],
  [
    "What happens at the limit?",
    "New alerts are refused with a clear message until the month, day or hour resets. You are never charged extra.",
  ],
  [
    "Can I cancel?",
    "Yes, from your account page. The plan stays active until the end of the month you paid for.",
  ],
  [
    "Can I run it myself?",
    "Yes. The self-hosted version has none of these limits, and it can query your Prometheus, Loki and Tempo directly.",
  ],
] as const;
export default async function Pricing() {
  if (!hostedWorkspaces()) notFound();
  const offer = await currentOffer();
  const perRun = plans.pro.price / plans.pro.limits.runs_per_month;
  return (
    <Site openSignup={offer.open_signup}>
      <section className="band first">
        <h1>Pay for the month, not for each incident.</h1>
        <p className="lead muted">
          At full use, {plans.pro.name} works out at {rupees(perRun)} an
          investigation. Every plan has the same agent and the same report.
        </p>
        {!offer.paid_plans && (
          <p className="callout" role="note">
            Paid plans are not on sale yet. These are the prices they will open
            with.
          </p>
        )}
        <PlanCards
          action={(name) =>
            name !== "free" && !offer.paid_plans ? (
              <span className="planstate">Not on sale yet</span>
            ) : offer.open_signup ? (
              <Link
                className={`button ${name === "pro" ? "primary" : ""}`}
                href="/signup"
              >
                {name === "free" ? "Start free" : "Start free, then upgrade"}
              </Link>
            ) : (
              <span className="planstate">By invite for now</span>
            )
          }
        />
        <p className="muted tiny">
          Every account starts on Free. You upgrade from your account page.
        </p>
      </section>
      <section className="band prose">
        <h2>Questions</h2>
        {questions.map(([question, answer]) => (
          <details key={question}>
            <summary>{question}</summary>
            <p>{answer}</p>
          </details>
        ))}
      </section>
    </Site>
  );
}
