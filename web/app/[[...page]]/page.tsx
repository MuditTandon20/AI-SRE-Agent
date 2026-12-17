import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { cookieName, validSession } from "@/lib/auth";
import { AppShell } from "@/components/app-shell";
import { ConsolePage } from "@/components/console-page";
import { publicDemo } from "@/lib/public-demo";

// Session and deployment mode are per request; never prerender this page.
export const dynamic = "force-dynamic";
export default async function Page({
  params,
}: {
  params: Promise<{ page?: string[] }>;
}) {
  const demo = publicDemo();
  if (!demo && !validSession((await cookies()).get(cookieName)?.value))
    redirect("/login");
  const path = (await params).page || [demo ? "comparison" : "overview"];
  if (!path.length) redirect("/overview");
  return (
    <AppShell demo={demo}>
      <ConsolePage path={path} />
    </AppShell>
  );
}
