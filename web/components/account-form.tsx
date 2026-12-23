"use client";
import { useState } from "react";
import Link from "next/link";
import { UserPlus } from "lucide-react";

// Creates a workspace: from an invite when a token is passed, otherwise by open sign-up.
// token: undefined = open sign-up, null = still reading the link, "" = bad link.
export function AccountForm({ token }: { token?: string | null }) {
  const invited = token !== undefined;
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
            const response = await fetch(
              invited ? "/api/invite" : "/api/signup",
              {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                  ...(invited && { token }),
                  username: String(form.get("username") || "").toLowerCase(),
                  password: form.get("password"),
                  workspace_name: form.get("workspace_name"),
                }),
              },
            );
            if (!response.ok) throw new Error((await response.json()).detail);
            // A full load, so that nothing from the previous session stays in memory.
            window.location.replace("/setup");
          } catch (e) {
            setError(e instanceof Error ? e.message : "Sign-up failed");
            setBusy(false);
          }
        }}
      >
        <div className="brandmark">
          <UserPlus size={25} />
        </div>
        <h1>{invited ? "You are invited" : "Start free"}</h1>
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
            <p className="tiny muted">
              Save your password: there is no email reset. By creating a
              workspace you accept the <Link href="/terms">terms</Link> and{" "}
              <Link href="/privacy">privacy notice</Link>.
            </p>
            <button className="primary" disabled={busy || token === null}>
              {busy ? "Creating…" : "Create workspace"}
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
