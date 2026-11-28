"use client";
export default function ErrorPage({ reset }: { reset: () => void }) {
  return (
    <main className="login">
      <div className="card" role="alert">
        <h1>Workspace could not load</h1>
        <p>
          Check the API connection and matching frontend/backend versions, then
          retry.
        </p>
        <button className="primary" onClick={reset}>
          Try again
        </button>
      </div>
    </main>
  );
}
