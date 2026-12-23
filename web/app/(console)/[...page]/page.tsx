import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { ConsolePage } from "@/components/console-page";
import { cookieName, sessionMember, validSession } from "@/lib/auth";
import { hostedWorkspaces, publicDemo } from "@/lib/public-demo";

// Session and deployment mode are per request; never prerender this page.
export const dynamic = "force-dynamic";
export default async function Page({
  params,
}: {
  params: Promise<{ page: string[] }>;
}) {
  const session = (await cookies()).get(cookieName)?.value;
  if (!publicDemo() && !validSession(session)) redirect("/login");
  return (
    <ConsolePage
      path={(await params).page}
      member={hostedWorkspaces() ? sessionMember(session) : null}
    />
  );
}
