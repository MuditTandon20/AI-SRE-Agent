import { notFound } from "next/navigation";
import { InviteForm } from "@/components/invite-form";
import { hostedWorkspaces } from "@/lib/public-demo";

export const dynamic = "force-dynamic";
// The token sits after "#" in the link, so it never reaches a server or its logs.
export default function Invite() {
  if (!hostedWorkspaces()) notFound();
  return <InviteForm />;
}
