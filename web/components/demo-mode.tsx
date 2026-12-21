"use client";
import { createContext, useContext } from "react";

const DemoMode = createContext(false);
export const DemoModeProvider = DemoMode.Provider;
// Presentation only. The console proxy and the API each enforce read-only access.
// True for the public demo and for workspace members: neither gets operator controls.
export const useDemoMode = () => useContext(DemoMode);

export type MemberInfo = { workspace: number; username: string } | null;
const Member = createContext<MemberInfo>(null);
export const MemberProvider = Member.Provider;
// A signed-in member of a hosted workspace, or null.
export const useMember = () => useContext(Member);
