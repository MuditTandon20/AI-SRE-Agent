import { LoginForm } from "@/components/login-form";
import { hostedWorkspaces } from "@/lib/public-demo";

export default function Login() {
  return <LoginForm hosted={hostedWorkspaces()} />;
}
