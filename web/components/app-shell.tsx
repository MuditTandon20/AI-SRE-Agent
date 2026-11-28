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
} from "lucide-react";
import { Badge, useApi } from "./shared";
import type { Status } from "@/lib/schemas";
const links = [
  ["/overview", "Overview", LayoutDashboard],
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
export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const { data, error } = useApi<Status>("/console/status", 15000);
  const { data: identity } = useApi<{ name: string; role: string }>("/auth/me");
  const current = [...links]
    .sort((a, b) => b[0].length - a[0].length)
    .find(([path]) => pathname.startsWith(path));
  return (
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
          <span className="dot" /> Self-hosted workspace
          <small>Evidence before explanation</small>
        </div>
        <div className="navlabel">Workspace</div>
        <nav aria-label="Primary navigation">
          {links.map(([path, label, Icon]) => (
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
        <Link href="/onboarding" className="setup-link">
          Getting started <ArrowUpRight size={15} />
        </Link>
        <div className="sidebottom">
          <ShieldCheck size={16} />
          <span>
            Read-only investigation<small>Recommendations require review</small>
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
                identity ? `${identity.name} (${identity.role})` : "Operator"
              }
              title={
                identity ? `${identity.name} (${identity.role})` : "Operator"
              }
            >
              {identity?.name?.slice(0, 2).toUpperCase() || "OP"}
            </div>
          </div>
        </header>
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
  );
}
