import { LoginForm } from "@/components/login-form";
import { currentOffer } from "@/lib/offer";
import { hostedWorkspaces } from "@/lib/public-demo";

export default async function Login() {
  return (
    <LoginForm
      hosted={hostedWorkspaces()}
      openSignup={(await currentOffer()).open_signup}
    />
  );
}
