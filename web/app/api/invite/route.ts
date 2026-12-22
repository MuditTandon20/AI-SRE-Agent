import { createAccount } from "@/lib/create-account";

// Accepts an invite: creates the member's workspace and signs them in.
export async function POST(request: Request) {
  return createAccount(request, "/auth/invite", [
    "token",
    "username",
    "password",
    "workspace_name",
  ]);
}
