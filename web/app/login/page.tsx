"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { ShieldCheck } from "lucide-react";
export default function Login() {
  const router = useRouter();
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
            router.replace("/overview");
          } catch (e) {
            setError(e instanceof Error ? e.message : "Sign-in failed");
            setBusy(false);
          }
        }}
      >
        <div className="brandmark">
          <ShieldCheck size={25} />
        </div>
        <p className="eyebrow">Self-hosted reliability console</p>
        <h1>AI SRE Agent</h1>
        <p className="muted">
          Sign in to investigate incidents and inspect the evidence.
        </p>
        <label>
          Username (for named accounts)
          <input name="username" autoComplete="username" maxLength={64} />
        </label>
        <label>
          Console password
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
          Use the console password set by your operator.
        </p>
      </form>
    </main>
  );
}
