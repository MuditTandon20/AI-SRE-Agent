import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { Landing } from "@/components/landing";
import { cookieName, sessionMember } from "@/lib/auth";
import { currentOffer } from "@/lib/offer";
import { hostedWorkspaces, publicDemo } from "@/lib/public-demo";

// Session and deployment mode are per request; never prerender this page.
export const dynamic = "force-dynamic";
export default async function Home() {
  if (!hostedWorkspaces()) redirect(publicDemo() ? "/comparison" : "/overview");
  if (sessionMember((await cookies()).get(cookieName)?.value))
    redirect("/overview");
  return <Landing offer={await currentOffer()} />;
}
