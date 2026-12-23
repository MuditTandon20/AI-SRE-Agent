import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { AppShell } from "@/components/app-shell";
import { cookieName, sessionMember, validSession } from "@/lib/auth";
import { hostedWorkspaces, publicDemo } from "@/lib/public-demo";

// The shell stays in place while pages change. A layout is not rendered again on
// navigation, so each page checks the session too.
export default async function ConsoleLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const demo = publicDemo();
  const hosted = hostedWorkspaces();
  const session = (await cookies()).get(cookieName)?.value;
  if (!demo && !validSession(session)) redirect("/login");
  return (
    <AppShell
      demo={demo}
      member={hosted ? sessionMember(session) : null}
      hosted={hosted}
    >
      {children}
    </AppShell>
  );
}
