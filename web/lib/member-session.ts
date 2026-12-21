import { cookies } from "next/headers";
import {
  cookieName,
  makeSession,
  memberSubject,
  sessionSeconds,
} from "@/lib/auth";

export async function setMemberSession(reply: {
  workspace_id: number;
  username: string;
}) {
  (await cookies()).set(
    cookieName,
    makeSession(
      Date.now(),
      memberSubject({
        workspace: reply.workspace_id,
        username: reply.username,
      }),
    ),
    {
      httpOnly: true,
      sameSite: "strict",
      secure: process.env.COOKIE_SECURE !== "false",
      path: "/",
      maxAge: sessionSeconds,
    },
  );
}
