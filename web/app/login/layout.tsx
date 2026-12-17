import { redirect } from "next/navigation";
import { publicDemo } from "@/lib/public-demo";

export const dynamic = "force-dynamic";
export default function LoginLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  if (publicDemo()) redirect("/");
  return children;
}
