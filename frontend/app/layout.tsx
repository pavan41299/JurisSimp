import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";
// These fonts are built into the app, so nothing is downloaded while it runs.
import "@fontsource-variable/baloo-2";
import "@fontsource/mukta/400.css";
import "@fontsource/mukta/600.css";
import "@fontsource/mukta/700.css";
import "./globals.css";

export const metadata: Metadata = {
  title: "JurisSimplify",
  description: "Read Indian court judgments in plain English beside the original text.",
};
export const viewport: Viewport = { themeColor: "#c2185b" };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
