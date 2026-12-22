import type { Metadata } from "next";
import { notFound, redirect } from "next/navigation";
import { AccountForm } from "@/components/account-form";
import { currentOffer } from "@/lib/offer";
import { hostedWorkspaces } from "@/lib/public-demo";

export const metadata: Metadata = { title: "Start free · AI SRE Agent" };
export default async function SignUp() {
  if (!hostedWorkspaces()) notFound();
  if (!(await currentOffer()).open_signup) redirect("/login");
  return <AccountForm />;
}
