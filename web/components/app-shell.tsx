"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import {
  Activity,
  LayoutDashboard,
  Siren,
  Server,
  Plug,
  BrainCircuit,
  BookOpen,
  History,
  Bell,
  ShieldCheck,
  Settings,
  Menu,
  X,
  ArrowUpRight,
  LogOut,
  LogIn,
  Scale,
  Webhook,
  CircleUser,
} from "lucide-react";
import { DemoModeProvider, MemberProvider, type MemberInfo } from "./demo-mode";
import { Badge, useApi } from "./shared";
import { ThemePicker } from "./theme-picker";
import type { Status } from "@/lib/schemas";
const links = [
  ["/overview", "Overview", LayoutDashboard],
  ["/comparison", "LLM vs rules", Scale],
  ["/incidents", "Incidents", Siren],
  ["/services", "Services", Server],
  ["/dependencies", "Dependencies", Activity],
  ["/benchmarks", "Benchmarks", BrainCircuit],
  ["/investigations", "Investigations", Activity],
  ["/integrations", "Integrations", Plug],
  ["/settings/ai", "AI & Models", BrainCircuit],
  ["/runbooks", "Runbooks", BookOpen],
  ["/history", "History", History],
  ["/notifications", "Notifications", Bell],
  ["/policies-audit", "Policies & Audit", ShieldCheck],
  ["/settings", "Settings", Settings],
  ["/setup", "Connect alerts", Webhook],
  ["/account", "Plan & account", CircleUser],
] as const;
const demoLinks = [
  "/comparison",
  "/overview",
  "/incidents",
  "/investigations",
  "/runbooks",
];
const memberLinks = [
  "/overview",
  "/incidents",
  "/investigations",
  "/setup",
  "/runbooks",
  "/account",
];
// Pages about a member's own workspace, which a self-hosted console does not have.
const hostedOnly: string[] = ["/setup", "/account"];
export function AppShell({
  children,
  demo = false,
  member = null,
  hosted = false,
}: {
  children: React.ReactNode;
  demo?: boolean;
  member?: MemberInfo;
  hosted?: boolean;
}) {
  const pathname = usePathname();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const { data, error } = useApi<Status>("/console/status", 15000);
  const { data: identity } = useApi<{ name: string; role: string }>(
    demo ? null : "/auth/me",
  );
  const { data: workspace } = useApi<{ name: string }>(
    member ? "/workspace" : null,
  );
  useEffect(() => {
    // Restart any run the host stopped early; cheap when nothing is waiting.
    if (member)
      void fetch("/api/backend/workspace/drain", { method: "POST" }).catch(
        () => undefined,
      );
  }, [member]);
  const allowed = member ? memberLinks : demo ? demoLinks : null;
  const visible = links.filter(([path]) =>
    allowed ? allowed.includes(path) : !hostedOnly.includes(path),
  );
  const current = [...links]
    .sort((a, b) => b[0].length - a[0].length)
    .find(([path]) =>
      pathname === "/" && demo
        ? path === "/comparison"
        : pathname.startsWith(path),
    );
  return (
    <MemberProvider value={member}>
      <DemoModeProvider value={demo}>
        <div className="shell">
          <a className="skip" href="#main">
            Skip to content
          </a>
          {open && (
            <button
              className="overlay"
              aria-label="Close navigation"
              onClick={() => setOpen(false)}
            />
          )}
          <aside className={`sidebar ${open ? "open" : ""}`}>
            <Link href={hosted ? "/" : "/overview"} className="brand">
              <div className="brandmark">
                <Activity size={24} />
              </div>
              <span>
                <b>AI SRE Agent</b>
                <small>RELIABILITY CONSOLE</small>
              </span>
            </Link>
            <div className="workspace">
              <span className="dot" />{" "}
              {member
                ? workspace?.name || "Your workspace"
                : demo
                  ? "Public read-only demo"
                  : "Self-hosted workspace"}
              <small>
                {member
                  ? `Signed in as ${member.username}`
                  : "Evidence before explanation"}
              </small>
            </div>
            <div className="navlabel">Workspace</div>
            <nav aria-label="Primary navigation">
              {visible.map(([path, label, Icon]) => (
                <Link
                  key={path}
                  href={path}
                  className={current?.[0] === path ? "active" : ""}
                  aria-current={current?.[0] === path ? "page" : undefined}
                  onClick={() => setOpen(false)}
                >
                  <Icon size={17} />
                  {label}
                </Link>
              ))}
            </nav>
            {!demo && (
              <Link href="/onboarding" className="setup-link">
                Getting started <ArrowUpRight size={15} />
              </Link>
            )}
            <div className="sidebottom">
              <ShieldCheck size={16} />
              <span>
                Read-only investigation
                <small>Recommendations require review</small>
              </span>
            </div>
          </aside>
          <div className="main">
            <header className="topbar">
              <div className="row">
                <button
                  className="mobilemenu iconbutton"
                  aria-expanded={open}
                  aria-label="Toggle navigation"
                  onClick={() => setOpen(!open)}
                >
                  {open ? <X size={19} /> : <Menu size={19} />}
                </button>
                <span className="crumb">
                  Workspace <span>/</span>{" "}
                  <b>{current?.[1] || "Getting started"}</b>
                </span>
              </div>
              <div className="row">
                <Badge>
                  {error
                    ? "API unavailable"
                    : member
                      ? "Private workspace"
                      : data
                        ? `${data.mode} mode`
                        : "Checking API"}
                </Badge>
                {!member && (
                  <span className="hide-mobile tiny muted">
                    {data?.ai.provider || "Provider unknown"}
                  </span>
                )}
                <ThemePicker />
                {demo && hosted && !member && (
                  <Link className="button" href="/login">
                    <LogIn size={14} /> Sign in
                  </Link>
                )}
                {(!demo || member) && (
                  <>
                    <button
                      className="iconbutton"
                      title="Sign out"
                      aria-label="Sign out"
                      onClick={async () => {
                        await fetch("/api/session", { method: "DELETE" });
                        router.replace(member ? "/" : "/login");
                        router.refresh();
                      }}
                    >
                      <LogOut size={16} />
                    </button>
                    <div
                      className="avatar"
                      aria-label={
                        member
                          ? member.username
                          : identity
                            ? `${identity.name} (${identity.role})`
                            : "Operator"
                      }
                      title={
                        member
                          ? member.username
                          : identity
                            ? `${identity.name} (${identity.role})`
                            : "Operator"
                      }
                    >
                      {(member?.username || identity?.name)
                        ?.slice(0, 2)
                        .toUpperCase() || "OP"}
                    </div>
                  </>
                )}
              </div>
            </header>
            {member ? (
              <p className="demobanner" role="note">
                Private to your workspace. Alerts you send are investigated
                within about a minute, using only the evidence sent with them.
              </p>
            ) : (
              demo && (
                <p className="demobanner" role="note">
                  Every incident here is synthetic. Visitors can look but not
                  change anything. New investigations run on a schedule.
                  {hosted && " Sign in to send your own alerts."}
                </p>
              )
            )}
            <main id="main" className="content">
              <div className="page" key={pathname}>
                {children}
              </div>
            </main>
            <footer>
              <span className="dot" /> API:{" "}
              {error ? "unavailable" : data?.api || "unknown"}
              <span>
                Database: {error ? "unknown" : data?.database || "unknown"}
              </span>
              <span>
                Worker:{" "}
                {member ? "runs on each alert" : data?.worker || "unknown"}
              </span>
              <span>Model: {data?.ai.health || "unknown"}</span>
              <span className="footer-end">
                All timestamps UTC{!hosted && " · Self-hosted"}
              </span>
            </footer>
          </div>
        </div>
      </DemoModeProvider>
    </MemberProvider>
  );
}
