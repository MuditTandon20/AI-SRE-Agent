import type { Metadata } from "next";
import "./globals.css";
export const metadata: Metadata = {
  title: "AI SRE Agent · Reliability Console",
  description: "Evidence-driven incident investigation",
};
export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
