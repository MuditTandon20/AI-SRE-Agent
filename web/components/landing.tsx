import Link from "next/link";
import {
  ArrowRight,
  FileSearch,
  KeyRound,
  Lock,
  Scale,
  Send,
  ShieldCheck,
} from "lucide-react";
import { plans, rupees } from "@/lib/plans";
import type { Offer } from "@/lib/offer";
import { Site } from "./site";

const steps = [
  [
    Send,
    "Your alert arrives",
    "Alertmanager or one HTTP call sends the alert with the logs and metric values you already have.",
  ],
  [
    FileSearch,
    "The agent weighs it",
    "It reads the evidence one source at a time and compares causes. When the evidence is too thin, it says so.",
  ],
  [
    Scale,
    "You check its work",
    "Each cause links to the evidence behind it, with what is missing and what to look at next.",
  ],
] as const;
const promises = [
  [
    Lock,
    "No access to your systems",
    "It sees only what you send. There is no agent to install and no cloud role to grant.",
  ],
  [
    KeyRound,
    "Your own model key",
    "Bring a Groq key and pay Groq directly. It is encrypted and never shown again.",
  ],
  [
    ShieldCheck,
    "Separate by design",
    "The database itself keeps workspaces apart, and common secrets are masked before storage.",
  ],
] as const;
export function Landing({ offer }: { offer: Offer }) {
  const { open_signup: openSignup, paid_plans: paidPlans } = offer;
  return (
    <Site openSignup={openSignup} paidPlans={paidPlans}>
      <section className="hero">
        <div className="herotext">
          <h1>Know the likely cause before you open the third dashboard.</h1>
          <p>
            Send an alert with its logs and metrics. In about a minute you get a
            short report: probable causes, the evidence for each, and what to
            check next.
          </p>
          <div className="actions">
            <Link
              className="button primary large"
              href={openSignup ? "/signup" : "/comparison"}
            >
              {openSignup ? "Start free" : "See the live demo"}
              <ArrowRight size={16} />
            </Link>
            <Link
              className="button large"
              href={openSignup ? "/comparison" : "/login"}
            >
              {openSignup ? "See the live demo" : "Sign in"}
            </Link>
          </div>
        </div>
        <figure className="trace">
          <figcaption>Example: checkout returning 503s</figcaption>
          <ol>
            <li>
              <b>14:02 Alert</b>5xx ratio 0.2% → 7.9% on POST /checkout
            </li>
            <li>
              <b>Logs</b>
              <code>PoolAcquisitionTimeout: pool of size 20 exhausted</code>
            </li>
            <li>
              <b>Metrics</b>
              <code>db connections in use: 20 of 20</code>
            </li>
            <li>
              <b>Changes</b>
              <code>13:58 deploy: nightly export moved into API pod</code>
            </li>
            <li className="answerline">
              <b>Likely cause</b>
              Database pool exhaustion, after the export began holding
              connections. Three sources cited.
            </li>
          </ol>
        </figure>
      </section>
      <section className="band">
        <h2>From alert to report</h2>
        <div className="grid cols3">
          {steps.map(([Icon, title, text]) => (
            <div className="card" key={title}>
              <Icon size={20} className="cardicon" />
              <h3>{title}</h3>
              <p className="muted">{text}</p>
            </div>
          ))}
        </div>
      </section>
      <section className="band">
        <h2>Careful with your production data</h2>
        <div className="grid cols3">
          {promises.map(([Icon, title, text]) => (
            <div key={title}>
              <Icon size={20} className="cardicon" />
              <h3>{title}</h3>
              <p className="muted">{text}</p>
            </div>
          ))}
        </div>
      </section>
      <section className="band closing">
        <div>
          <h2>
            Free for {plans.free.limits.runs_per_month} investigations a month
          </h2>
          <p className="muted">
            {paidPlans
              ? `${plans.pro.name} is ${rupees(plans.pro.price)} a month for ${plans.pro.limits.runs_per_month}. No per-seat price.`
              : openSignup
                ? "No card needed. There is nothing to buy."
                : "New workspaces are by invite for now. There is nothing to buy."}
          </p>
        </div>
        {paidPlans && (
          <Link className="button large" href="/pricing">
            Compare plans
          </Link>
        )}
      </section>
    </Site>
  );
}
