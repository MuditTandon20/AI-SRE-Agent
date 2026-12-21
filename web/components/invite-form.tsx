"use client";
import { useState, useSyncExternalStore } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { UserPlus } from "lucide-react";
let captured: string | null = null;
// Read the token once, then keep it out of the address bar and history.
function readToken() {
  if (captured === null) {
    const value = window.location.hash.slice(1);
    captured = /^[A-Za-z0-9_-]{20,100}$/.test(value) ? value : "";
    if (value) window.history.replaceState(null, "", "/invite");
  }
  return captured;
}
const noSubscription = () => () => undefined;
export function InviteForm() {
  const router = useRouter();
  const token = useSyncExternalStore(noSubscription, readToken, () => null);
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
          const form = new FormData(event.currentTarget);
          try {
            const response = await fetch("/api/invite", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                token,
                username: String(form.get("username") || "").toLowerCase(),
                password: form.get("password"),
                workspace_name: form.get("workspace_name"),
              }),
            });
            if (!response.ok) throw new Error((await response.json()).detail);
            router.replace("/setup");
          } catch (e) {
            setError(e instanceof Error ? e.message : "Sign-up failed");
            setBusy(false);
          }
        }}
      >
        <div className="brandmark">
          <UserPlus size={25} />
        </div>
        <p className="eyebrow">You are invited</p>
        <h1>AI SRE Agent</h1>
        <p className="muted">
          Create your private workspace. Your monitoring sends alerts with
          recent logs and metrics, and the agent explains what likely went
          wrong.
        </p>
        {token === "" ? (
          <p role="alert" className="error">
            This invite link is incomplete. Open the full link you were sent.
          </p>
        ) : (
          <>
            <label>
              Username
              <input
                name="username"
                autoComplete="username"
                pattern="[a-z0-9][a-z0-9_.\-]{2,31}"
                title="3-32 lowercase letters, digits, dot, dash or underscore"
                maxLength={32}
                required
              />
            </label>
            <label>
              Password (at least 10 characters)
              <input
                name="password"
                type="password"
                autoComplete="new-password"
                minLength={10}
                maxLength={200}
                required
              />
            </label>
            <label>
              Workspace name
              <input
                name="workspace_name"
                placeholder="e.g. Payments team"
                maxLength={60}
                required
              />
            </label>
            <button className="primary" disabled={busy || !token}>
              {busy ? "Creating…" : "Create workspace →"}
            </button>
          </>
        )}
        {error && (
          <p role="alert" className="error">
            {error}
          </p>
        )}
        <p className="tiny muted">
          Already have an account? <Link href="/login">Sign in</Link>.
        </p>
      </form>
    </main>
  );
}
