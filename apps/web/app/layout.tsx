import type { Metadata } from "next";
import type { ReactNode } from "react";
import "./globals.css";

export const metadata: Metadata = {
  title: "PrimeBitWeb AI Company OS",
  description: "Company operating system with AI employees.",
};

// System fonts for now: nothing is downloaded at build time.
// Brand fonts (Barlow, IBM Plex Sans Arabic) arrive with the Phase 4 layout.
//
// suppressHydrationWarning on <html> and <body>: browser extensions (Grammarly,
// screen recorders, password managers...) add attributes to these two tags before
// React hydrates, which triggers a false "hydration mismatch". It only ignores
// attribute differences on these two elements, not on the page content.
// Phase 4 also needs it on <html> for the theme and language switch.
export default function RootLayout({ children }: Readonly<{ children: ReactNode }>) {
  return (
    <html lang="en" dir="ltr" className="h-full antialiased" suppressHydrationWarning>
      <body className="flex min-h-full flex-col" suppressHydrationWarning>{children}</body>
    </html>
  );
}
