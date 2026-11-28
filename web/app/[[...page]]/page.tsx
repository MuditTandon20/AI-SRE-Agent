import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { cookieName, validSession } from "@/lib/auth";
import { AppShell } from "@/components/app-shell";
import { ConsolePage } from "@/components/console-page";
export default async function Page({
  params,
}: {
  params: Promise<{ page?: string[] }>;
}) {
  if (!validSession((await cookies()).get(cookieName)?.value))
    redirect("/login");
  const path = (await params).page || ["overview"];
  if (!path.length) redirect("/overview");
  return (
    <AppShell>
      <ConsolePage path={path} />
    </AppShell>
  );
}
