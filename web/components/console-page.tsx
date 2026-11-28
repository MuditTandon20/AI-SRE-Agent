"use client";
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
export function ConsolePage({ path }: { path: string[] }) {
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
