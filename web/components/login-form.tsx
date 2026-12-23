"use client";
import { useState } from "react";
import Link from "next/link";
import { ShieldCheck } from "lucide-react";
export function LoginForm({
  hosted = false,
  openSignup = false,
}: {
  hosted?: boolean;
  openSignup?: boolean;
}) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <main className="login">
      <form
        className="card"
        onSubmit={async (event) => {
          event.preventDefault();
          setBusy(true);
          setError("");
          const form = event.currentTarget;
          try {
            const response = await fetch("/api/session", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                username: new FormData(form).get("username"),
                password: new FormData(form).get("password"),
              }),
            });
            form.reset();
            if (!response.ok) throw new Error((await response.json()).detail);
            // A full load, so that nothing from the previous session stays in memory.
            window.location.replace("/overview");
          } catch (e) {
            setError(e instanceof Error ? e.message : "Sign-in failed");
            setBusy(false);
          }
        }}
      >
        <div className="brandmark">
          <ShieldCheck size={25} />
        </div>
        <p className="eyebrow">
          {hosted
            ? "Your private workspace"
            : "Self-hosted reliability console"}
        </p>
        <h1>AI SRE Agent</h1>
        <p className="muted">
          {hosted
            ? "Sign in to see the incidents your systems sent and the agent's reports."
            : "Sign in to investigate incidents and inspect the evidence."}
        </p>
        <label>
          {hosted ? "Username" : "Username (for named accounts)"}
          <input
            name="username"
            autoComplete="username"
            maxLength={64}
            required={hosted}
          />
        </label>
        <label>
          {hosted ? "Password" : "Console password"}
          <input
            name="password"
            type="password"
            autoComplete="current-password"
            required
          />
        </label>
        <button className="primary" disabled={busy}>
          {busy ? "Signing in…" : "Open workspace →"}
        </button>
        {error && (
          <p role="alert" className="error">
            {error}
          </p>
        )}
        <p className="tiny muted">
          {hosted ? (
            <>
              No account?{" "}
              {openSignup ? (
                <Link href="/signup">Start free</Link>
              ) : (
                "Accounts are by invite only"
              )}
              , or <Link href="/comparison">browse the public demo</Link>.
              Forgot your password? Ask whoever runs this site to reset it.
            </>
          ) : (
            "Use the console password set by your operator."
          )}
        </p>
      </form>
    </main>
  );
}
