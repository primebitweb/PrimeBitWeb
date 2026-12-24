import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";
import "@fontsource/barlow/400.css";
import "@fontsource/barlow/600.css";
import "@fontsource/barlow/700.css";
import "@fontsource/ibm-plex-sans-arabic/400.css";
import "@fontsource/ibm-plex-sans-arabic/600.css";
import "./globals.css";
import { Providers } from "@/components/providers";
import { PREFS_INIT_SCRIPT } from "@/lib/prefs";

export const metadata: Metadata = {
  title: "PrimeBitWeb AI Company OS",
  description: "Company operating system with AI employees.",
};

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#f1f3f1" },
    { media: "(prefers-color-scheme: dark)", color: "#010f2a" },
  ],
};

// Identity fonts, self-hosted from npm (@fontsource): Barlow 400/600/700, IBM Plex Sans Arabic 400/600.
//
// suppressHydrationWarning on <html> and <body>: the init script sets lang, dir and the
// theme class before React hydrates, and browser extensions add attributes to these two
// tags. It only ignores attribute differences on these two elements, not page content.
export default function RootLayout({ children }: Readonly<{ children: ReactNode }>) {
  return (
    <html lang="ar" dir="rtl" className="h-full antialiased" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: PREFS_INIT_SCRIPT }} />
      </head>
      <body className="min-h-full" suppressHydrationWarning>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
