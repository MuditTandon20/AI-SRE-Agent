import Link from "next/link";
import { ArrowRight, KeyRound, Lock, ShieldCheck } from "lucide-react";
import { plans, rupees } from "@/lib/plans";
import type { Offer } from "@/lib/offer";
import { KindIcon } from "./citation";
import { Replay } from "./replay";
import { Badge } from "./shared";
import { Site } from "./site";

const request = `{
  "title": "Checkout 503s",
  "service": "checkout-api",
  "evidence": [
    { "kind": "logs",
      "content": "PoolAcquisitionTimeout: …" },
    { "kind": "metrics",
      "content": "connections in use: 20 of 20" }
  ]
}`;
const cited = [
  ["logs", "PoolAcquisitionTimeout: pool of size 20 exhausted"],
  ["metrics", "db connections in use: 20 of 20"],
  ["change", "13:58 nightly export moved into the API pod"],
];
const fixes = [
  ["Stop the work that is holding connections", "low risk"],
  ["Release connections sooner in the code", "medium risk"],
  ["Raise the pool size within the database limit", "medium risk"],
];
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
            Send an alert with its logs and metrics. In about a minute you get
            the likely cause, the evidence behind it, and fixes to choose from.
            You make the call.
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
        <Replay />
      </section>
      <section className="band story">
        <article>
          <div>
            <h2>Send what you already have</h2>
            <p className="muted">
              Point Alertmanager at your workspace, or make one HTTP call with
              the logs and metric values around the alert.
            </p>
          </div>
          <pre className="exhibit">{request}</pre>
        </article>
        <article>
          <div>
            <h2>See why, not only what</h2>
            <p className="muted">
              The agent reads one source at a time and compares causes. Every
              claim opens the evidence behind it. When the evidence is too thin,
              it says so and names no cause.
            </p>
          </div>
          <div className="exhibit reasons">
            {cited.map(([kind, text]) => (
              <p key={kind}>
                <KindIcon kind={kind} size={16} />
                <code>{text}</code>
              </p>
            ))}
            <b>Database pool exhaustion</b>
          </div>
        </article>
        <article>
          <div>
            <h2>Decide on the fix yourself</h2>
            <p className="muted">
              Each option states its risk, how to undo it, and how to check that
              it worked. Approve one or reject them all; your name and reason
              are kept. Nothing runs by itself.
            </p>
          </div>
          <ol className="exhibit choices">
            {fixes.map(([title, risk], index) => (
              <li key={title} className={index === 0 ? "on" : ""}>
                <span>{title}</span>
                <Badge>{risk}</Badge>
              </li>
            ))}
          </ol>
        </article>
      </section>
      <section className="band">
        <h2>Careful with your production data</h2>
        <div className="grid cols3">
          {promises.map(([Icon, title, text]) => (
            <div key={title} className="reveal">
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
