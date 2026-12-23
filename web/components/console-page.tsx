"use client";
import { useEffect } from "react";
import { useRouter } from "next/navigation";
import {
  Overview,
  IncidentList,
  IncidentDetail,
  Investigations,
  Onboarding,
} from "./workspace";
import { InvestigationReport } from "./report";
import { AISetup, Integrations } from "./configuration";
import {
  Audit,
  HistoryPage,
  Notifications,
  Runbooks,
  Services,
  SettingsPage,
} from "./operations";
import { Head } from "./shared";
import { Benchmarks, Dependencies } from "./analysis";
import { AnalystComparison } from "./comparison";
import {
  MemberProvider,
  useDemoMode,
  useMember,
  type MemberInfo,
} from "./demo-mode";
import { Setup } from "./setup";
import { Account } from "./account";

const demoPages = [
  "comparison",
  "overview",
  "incidents",
  "investigations",
  "runbooks",
];
const memberPages = [
  "overview",
  "incidents",
  "investigations",
  "setup",
  "runbooks",
  "account",
];
export function ConsolePage({
  path,
  member,
}: {
  path: string[];
  member: MemberInfo;
}) {
  const router = useRouter();
  const shell = useMember();
  // The session ended, or changed in another tab, since the shell was drawn.
  const stale =
    shell?.workspace !== member?.workspace ||
    shell?.username !== member?.username;
  useEffect(() => {
    if (stale) router.refresh();
  }, [stale, router]);
  return (
    <MemberProvider value={member}>
      <Content path={path} />
    </MemberProvider>
  );
}
function Content({ path }: { path: string[] }) {
  const demo = useDemoMode();
  const member = useMember();
  if (member && !memberPages.includes(path[0]))
    return (
      <Head
        eyebrow="Your workspace"
        title="Not part of your workspace"
        description="Choose a page from the navigation."
      />
    );
  if (path[0] === "setup" && member) return <Setup />;
  if (path[0] === "account" && member) return <Account />;
  if (demo && !member && !demoPages.includes(path[0]))
    return (
      <Head
        eyebrow="Public demo"
        title="Not part of the public demo"
        description="Choose a page from the navigation."
      />
    );
  if (path[0] === "comparison") return <AnalystComparison />;
  if (path[0] === "overview") return <Overview />;
  if (path[0] === "benchmarks") return <Benchmarks />;
  if (path[0] === "dependencies") return <Dependencies />;
  if (path[0] === "onboarding") return <Onboarding />;
  if (path[0] === "incidents")
    return path[1] ? <IncidentDetail id={path[1]} /> : <IncidentList />;
  if (path[0] === "investigations")
    return path[1] ? <InvestigationReport id={path[1]} /> : <Investigations />;
  if (path[0] === "settings")
    return path[1] === "ai" ? <AISetup /> : <SettingsPage />;
  if (path[0] === "integrations") return <Integrations />;
  if (path[0] === "services") return <Services />;
  if (path[0] === "runbooks") return <Runbooks />;
  if (path[0] === "history") return <HistoryPage />;
  if (path[0] === "notifications") return <Notifications />;
  if (path[0] === "policies-audit") return <Audit />;
  return (
    <Head
      eyebrow="404"
      title="Page unavailable"
      description="Choose a page from the workspace navigation."
    />
  );
}
