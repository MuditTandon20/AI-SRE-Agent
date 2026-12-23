import Link from "next/link";
import { Activity } from "lucide-react";
import { ThemePicker } from "./theme-picker";

// The frame around public pages: landing, pricing and terms.
export function Site({
  children,
  openSignup = false,
  paidPlans = false,
}: {
  children: React.ReactNode;
  openSignup?: boolean;
  paidPlans?: boolean;
}) {
  return (
    <div className="site">
      <a className="skip" href="#main">
        Skip to content
      </a>
      <header className="sitebar">
        <Link href="/" className="sitebrand">
          <span className="brandmark">
            <Activity size={20} />
          </span>
          AI SRE Agent
        </Link>
        <nav className="sitenav" aria-label="Site">
          <Link href="/comparison">Live demo</Link>
          {paidPlans && <Link href="/pricing">Pricing</Link>}
        </nav>
        <div className="row">
          <ThemePicker />
          <Link className="button" href="/login">
            Sign in
          </Link>
          {openSignup && (
            <Link className="button primary hide-mobile" href="/signup">
              Start free
            </Link>
          )}
        </div>
      </header>
      <main id="main">{children}</main>
      <footer>
        {paidPlans && <Link href="/pricing">Pricing</Link>}
        <Link href="/terms">Terms</Link>
        <Link href="/privacy">Privacy</Link>
        {paidPlans && <Link href="/refunds">Cancellation and refunds</Link>}
        <span className="footer-end">
          The agent suggests causes and fixes. It never changes your systems.
        </span>
      </footer>
    </div>
  );
}
