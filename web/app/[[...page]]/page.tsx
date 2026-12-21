import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { cookieName, sessionMember, validSession } from "@/lib/auth";
import { AppShell } from "@/components/app-shell";
import { ConsolePage } from "@/components/console-page";
import { hostedWorkspaces, publicDemo } from "@/lib/public-demo";

// Session and deployment mode are per request; never prerender this page.
export const dynamic = "force-dynamic";
export default async function Page({
  params,
}: {
  params: Promise<{ page?: string[] }>;
}) {
  const demo = publicDemo();
  const session = (await cookies()).get(cookieName)?.value;
  const member = hostedWorkspaces() ? sessionMember(session) : null;
  if (!demo && !validSession(session)) redirect("/login");
  const path = (await params).page || [
    member ? "overview" : demo ? "comparison" : "overview",
  ];
  if (!path.length) redirect("/overview");
  return (
    <AppShell demo={demo} member={member} hosted={hostedWorkspaces()}>
      <ConsolePage path={path} />
    </AppShell>
  );
}
