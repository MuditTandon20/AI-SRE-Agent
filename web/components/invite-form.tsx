"use client";
import { useSyncExternalStore } from "react";
import { AccountForm } from "./account-form";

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
  return (
    <AccountForm
      token={useSyncExternalStore(noSubscription, readToken, () => null)}
    />
  );
}
