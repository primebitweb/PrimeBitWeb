import type { Metadata } from "next";
import type { ReactNode } from "react";
import "./globals.css";

export const metadata: Metadata = {
  title: "PrimeBitWeb AI Company OS",
  description: "Company operating system with AI employees.",
};

// System fonts for now: nothing is downloaded at build time.
// Brand fonts (Barlow, IBM Plex Sans Arabic) arrive with the Phase 4 layout.
export default function RootLayout({ children }: Readonly<{ children: ReactNode }>) {
  return (
    <html lang="en" dir="ltr" className="h-full antialiased">
      <body className="flex min-h-full flex-col">{children}</body>
    </html>
  );
}
