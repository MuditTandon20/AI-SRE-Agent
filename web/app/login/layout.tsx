import { redirect } from "next/navigation";
import { hostedWorkspaces, publicDemo } from "@/lib/public-demo";

export const dynamic = "force-dynamic";
export default function LoginLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  // The plain public demo has no accounts; hosted workspaces have member sign-in.
  if (publicDemo() && !hostedWorkspaces()) redirect("/");
  return children;
}
