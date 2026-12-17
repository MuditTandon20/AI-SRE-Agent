"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";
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
  Scale,
} from "lucide-react";
import { DemoModeProvider } from "./demo-mode";
import { Badge, useApi } from "./shared";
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
] as const;
const demoLinks = [
  "/comparison",
  "/overview",
  "/incidents",
  "/investigations",
  "/runbooks",
];
export function AppShell({
  children,
  demo = false,
}: {
  children: React.ReactNode;
  demo?: boolean;
}) {
  const pathname = usePathname();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const { data, error } = useApi<Status>("/console/status", 15000);
  const { data: identity } = useApi<{ name: string; role: string }>(
    demo ? null : "/auth/me",
  );
  const visible = links.filter(
    ([path]) => !demo || (demoLinks as readonly string[]).includes(path),
  );
  const current = [...links]
    .sort((a, b) => b[0].length - a[0].length)
    .find(([path]) =>
      pathname === "/" && demo
        ? path === "/comparison"
        : pathname.startsWith(path),
    );
  return (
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
          <Link href="/overview" className="brand">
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
            {demo ? "Public read-only demo" : "Self-hosted workspace"}
            <small>Evidence before explanation</small>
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
                  : data
                    ? `${data.mode} mode`
                    : "Checking API"}
              </Badge>
              <span className="hide-mobile tiny muted">
                {data?.ai.provider || "Provider unknown"}
              </span>
              {!demo && (
                <>
                  <button
                    className="iconbutton"
                    title="Sign out"
                    aria-label="Sign out"
                    onClick={async () => {
                      await fetch("/api/session", { method: "DELETE" });
                      router.replace("/login");
                      router.refresh();
                    }}
                  >
                    <LogOut size={16} />
                  </button>
                  <div
                    className="avatar"
                    aria-label={
                      identity
                        ? `${identity.name} (${identity.role})`
                        : "Operator"
                    }
                    title={
                      identity
                        ? `${identity.name} (${identity.role})`
                        : "Operator"
                    }
                  >
                    {identity?.name?.slice(0, 2).toUpperCase() || "OP"}
                  </div>
                </>
              )}
            </div>
          </header>
          {demo && (
            <p className="demobanner" role="note">
              Every incident here is synthetic. Visitors can look but not change
              anything. New investigations run on a schedule.
            </p>
          )}
          <main id="main" className="content">
            {children}
          </main>
          <footer>
            <span className="dot" /> API:{" "}
            {error ? "unavailable" : data?.api || "unknown"}
            <span>
              Database: {error ? "unknown" : data?.database || "unknown"}
            </span>
            <span>Worker: {data?.worker || "unknown"}</span>
            <span>Model: {data?.ai.health || "unknown"}</span>
            <span className="footer-end">All timestamps UTC · Self-hosted</span>
          </footer>
        </div>
      </div>
    </DemoModeProvider>
  );
}
