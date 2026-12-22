"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { mutation } from "@/lib/api-client";
import { checkoutAddress, plans, type PlanName } from "@/lib/plans";
import { PlanCards } from "./plan-cards";
import { Badge, Head, State, useApi } from "./shared";
import type { Workspace } from "./setup";

const day = (value: string) =>
  new Date(value).toLocaleDateString("en-GB", {
    timeZone: "UTC",
    dateStyle: "long",
  });
const failure = (e: unknown) =>
  e instanceof Error ? e.message : "That did not work. Try again.";

function Meter({
  label,
  used,
  limit,
}: {
  label: string;
  used: number;
  limit: number | null;
}) {
  return (
    <div className={`meter ${limit !== null && used >= limit ? "full" : ""}`}>
      {label}: <b>{used.toLocaleString("en-IN")}</b>
      {limit === null ? ", no limit" : ` of ${limit.toLocaleString("en-IN")}`}
      {limit !== null && (
        <progress value={used} max={limit} aria-label={label} />
      )}
    </div>
  );
}
function CurrentPlan({
  workspace,
  refresh,
}: {
  workspace: Workspace;
  refresh: () => Promise<unknown>;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const { plan, subscription, usage, limits } = workspace;
  const name = plan === "invited" ? "Invited" : plans[plan].name;
  return (
    <div className="card">
      <div className="cardhead">
        <h2>Your plan</h2>
        <Badge>{name}</Badge>
      </div>
      {subscription && (
        <p>
          {subscription.renews
            ? subscription.status === "active"
              ? "Renews every month."
              : `Payment is ${subscription.status}. Check the message from Razorpay.`
            : "This plan will not renew."}
          {subscription.paid_until &&
            ` Paid until ${day(subscription.paid_until)}.`}
        </p>
      )}
      <Meter
        label="Investigations this month"
        used={usage.runs_this_month}
        limit={limits.runs_per_month}
      />
      <Meter
        label="Investigations in 24 hours"
        used={usage.runs_last_day}
        limit={limits.runs_per_day}
      />
      <Meter
        label="Stored incidents"
        used={usage.incidents}
        limit={limits.incidents}
      />
      {subscription?.renews && (
        <button
          disabled={busy}
          onClick={async () => {
            if (
              !window.confirm(
                "Stop renewing? The plan stays active until the end of the paid month.",
              )
            )
              return;
            setBusy(true);
            setError("");
            try {
              await mutation("/workspace/billing/cancel");
              await refresh();
            } catch (e) {
              setError(failure(e));
            }
            setBusy(false);
          }}
        >
          {busy ? "Cancelling…" : "Cancel plan"}
        </button>
      )}
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
    </div>
  );
}
function Upgrade({ workspace }: { workspace: Workspace }) {
  const [busy, setBusy] = useState<PlanName | null>(null);
  const [error, setError] = useState("");
  const { plan, subscription, billing } = workspace;
  return (
    <section className="space">
      <h2>Plans</h2>
      {billing.test_mode && (
        <p className="callout warning">
          Payments are in test mode. No money moves.
        </p>
      )}
      <PlanCards
        action={(name) =>
          name === plan ? (
            <span className="planstate">Your plan</span>
          ) : name === "free" ? null : !billing.available ? (
            <span className="planstate">Not on sale yet</span>
          ) : (
            <button
              className={name === "pro" ? "primary" : ""}
              disabled={busy !== null || !!subscription?.renews}
              title={
                subscription?.renews
                  ? "Cancel the current plan first"
                  : undefined
              }
              onClick={async () => {
                setBusy(name);
                setError("");
                try {
                  const reply = await mutation<{ checkout_url: string }>(
                    "/workspace/billing/checkout",
                    { plan: name },
                  );
                  const address = checkoutAddress(reply.checkout_url);
                  if (!address)
                    throw new Error("The payment page address was not valid.");
                  window.location.assign(address);
                } catch (e) {
                  setError(failure(e));
                  setBusy(null);
                }
              }}
            >
              {busy === name
                ? "Opening Razorpay…"
                : `Choose ${plans[name].name}`}
            </button>
          )
        }
      />
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      {billing.available && (
        <p className="muted tiny">
          You pay on Razorpay&apos;s page. The plan starts when Razorpay
          confirms the payment, usually within a minute.
        </p>
      )}
    </section>
  );
}
async function change(method: "PUT" | "DELETE", body: object) {
  const response = await fetch("/api/account", {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) throw new Error((await response.json()).detail);
}
function Password() {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [failed, setFailed] = useState(false);
  return (
    <form
      className="card"
      onSubmit={async (event) => {
        event.preventDefault();
        const form = event.currentTarget;
        const fields = new FormData(form);
        setBusy(true);
        setMessage("");
        try {
          await change("PUT", {
            current: fields.get("current"),
            new: fields.get("new"),
          });
          form.reset();
          setFailed(false);
          setMessage("Password changed. Other browsers are signed out.");
        } catch (e) {
          setFailed(true);
          setMessage(failure(e));
        }
        setBusy(false);
      }}
    >
      <h2>Password</h2>
      <label>
        Current password
        <input
          name="current"
          type="password"
          autoComplete="current-password"
          required
        />
      </label>
      <label>
        New password (at least 10 characters)
        <input
          name="new"
          type="password"
          autoComplete="new-password"
          minLength={10}
          maxLength={200}
          required
        />
      </label>
      <button disabled={busy}>{busy ? "Changing…" : "Change password"}</button>
      {message && (
        <p role={failed ? "alert" : "status"} className={failed ? "error" : ""}>
          {message}
        </p>
      )}
    </form>
  );
}
function DeleteWorkspace({ name }: { name: string }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  return (
    <form
      className="card"
      onSubmit={async (event) => {
        event.preventDefault();
        const password = new FormData(event.currentTarget).get("password");
        if (!window.confirm(`Delete "${name}" and everything in it? No undo.`))
          return;
        setBusy(true);
        setError("");
        try {
          await change("DELETE", { password });
          router.replace("/");
          router.refresh();
        } catch (e) {
          setError(failure(e));
          setBusy(false);
        }
      }}
    >
      <h2>Delete workspace</h2>
      <p className="muted">
        Removes your account, alerts, reports and keys, and stops any paid plan
        at once. This cannot be undone.
      </p>
      <label>
        Your password
        <input
          name="password"
          type="password"
          autoComplete="current-password"
          required
        />
      </label>
      <button className="danger" disabled={busy}>
        {busy ? "Deleting…" : "Delete workspace"}
      </button>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
    </form>
  );
}
export function Account() {
  // Polls so that a payment made on Razorpay's page shows up by itself.
  const { data, error, isLoading, mutate } = useApi<Workspace>(
    "/workspace",
    15000,
  );
  return (
    <>
      <Head
        eyebrow="Your account"
        title={data?.name || "Account"}
        description="Your plan, what you have used, and how to leave."
      />
      <State error={error} loading={isLoading} retry={() => void mutate()} />
      {data && (
        <>
          <CurrentPlan workspace={data} refresh={() => mutate()} />
          <Upgrade workspace={data} />
          <div className="grid cols2 space">
            <Password />
            <DeleteWorkspace name={data.name} />
          </div>
        </>
      )}
    </>
  );
}
