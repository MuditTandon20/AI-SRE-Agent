import type { Metadata } from "next";
import { cookies } from "next/headers";
import { readTheme, themeCookie } from "@/lib/themes";
import "./globals.css";
export const metadata: Metadata = {
  title: "AI SRE Agent · Reliability Console",
  description: "Evidence-driven incident investigation",
};
export default async function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  // Reading the cookie here also renders every page per request, which the CSP nonce needs.
  const theme = readTheme((await cookies()).get(themeCookie)?.value);
  return (
    <html lang="en" data-theme={theme}>
      <body>{children}</body>
    </html>
  );
}
