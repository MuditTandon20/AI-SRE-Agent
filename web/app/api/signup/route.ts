import { createAccount } from "@/lib/create-account";

// A Free workspace for anyone, when the API has OPEN_SIGNUP on.
export async function POST(request: Request) {
  return createAccount(request, "/auth/signup", [
    "username",
    "password",
    "workspace_name",
  ]);
}
